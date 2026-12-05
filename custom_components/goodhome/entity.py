"""Shared helpers for GoodHome entities."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN, POLLING_INTERVAL, POLLING_MAX_ATTEMPTS

_LOGGER = logging.getLogger(__name__)


class GoodHomeConfirmMixin:
    """Confirm a command in the background, so service calls return at once.

    The cloud takes a while to reflect a change. Entities show an optimistic
    state, then poll the coordinator here until the change shows up (or the
    timeout passes) and finally call ``on_done`` to drop the optimistic state.
    A newer command cancels the pending confirmation. Must be mixed into a
    CoordinatorEntity.
    """

    _confirm_task: asyncio.Task | None = None
    # The thermostat, the mode selector and the manual mode switch all drive
    # the radiator's mode. When one sends a command, the others drop what
    # they still show or are about to send: the newest command wins.
    _controls_mode = False

    def _mode_signal(self) -> str:
        return f"{DOMAIN}_mode_command_{self._device_id}"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._controls_mode:
            self.async_on_remove(
                async_dispatcher_connect(self.hass, self._mode_signal(), self._async_mode_changed_elsewhere)
            )

    @callback
    def _async_announce_mode_command(self) -> None:
        """Tell the radiator's other mode entities that this one sent a command."""
        async_dispatcher_send(self.hass, self._mode_signal(), self)

    @callback
    def _async_mode_changed_elsewhere(self, sender) -> None:
        if sender is self:
            return
        self._async_cancel_confirmation()
        self._async_drop_pending()
        self.async_write_ha_state()

    def _async_drop_pending(self) -> None:
        """Forget the optimistic state (and pending commands) of this entity."""

    def _async_cancel_confirmation(self) -> None:
        if self._confirm_task is not None and not self._confirm_task.done():
            self._confirm_task.cancel()
        self._confirm_task = None

    def _async_confirm_in_background(
        self,
        check: Callable[[], bool],
        description: str,
        on_done: Callable[[], None],
    ) -> None:
        self._async_cancel_confirmation()
        self._confirm_task = self.hass.async_create_background_task(
            self._async_confirm(check, description, on_done),
            name=f"goodhome confirm {self.entity_id}",
        )

    async def _async_confirm(
        self,
        check: Callable[[], bool],
        description: str,
        on_done: Callable[[], None],
    ) -> None:
        for attempt in range(1, POLLING_MAX_ATTEMPTS + 1):
            await asyncio.sleep(POLLING_INTERVAL)
            await self.coordinator.async_request_refresh()
            if check():
                _LOGGER.debug("%s confirmed after %s polls", description, attempt)
                break
        else:
            _LOGGER.warning(
                "%s not confirmed after %ss: showing the state the radiator reports",
                description,
                POLLING_MAX_ATTEMPTS * POLLING_INTERVAL,
            )
        on_done()
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        self._async_cancel_confirmation()
        await super().async_will_remove_from_hass()


def model_power_watts(state: dict) -> int | None:
    """Rated power read from the model name (e.g. "DLRIRFH1800" -> 1800 W)."""
    match = re.search(r"(\d+)$", state.get("codeName") or "")
    return int(match.group(1)) if match else None


def rated_power_watts(state: dict, override: int | None) -> int | None:
    """Rated power set by the user in the options, else the model's."""
    return override or model_power_watts(state)


def as_bool(value) -> bool | None:
    """Cloud booleans come as true/false, 0/1 or "0"/"1"; None if unknown."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true")


def _version(value) -> str | None:
    return str(value) if value not in (None, "") else None


def goodhome_device_info(device_id: str, name: str, state: dict | None) -> DeviceInfo:
    """Device page entry: model, firmware and hardware versions from the cloud."""
    state = state or {}
    return DeviceInfo(
        identifiers={(DOMAIN, device_id)},
        name=name,
        manufacturer="GoodHome",
        model=state.get("codeName") or None,
        sw_version=_version(state.get("fwVer")),
        hw_version=_version(state.get("HwVer")),
    )


class GoodHomeEntity(CoordinatorEntity):
    """Base of every GoodHome entity: one radiator, read from the coordinator."""

    def __init__(self, coordinator: DataUpdateCoordinator, device: dict) -> None:
        super().__init__(coordinator)
        self._device_id: str = device["id"]
        self._device_name: str = device["name"]

    def _get_device(self) -> dict | None:
        """This radiator in the last poll, or None if it is gone."""
        return next(
            (d for d in self.coordinator.data or [] if d["id"] == self._device_id), None
        )

    @property
    def available(self) -> bool:
        """Unavailable when the cloud can't be polled or the radiator is offline."""
        if not super().available:
            return False
        device = self._get_device()
        # as_bool: the cloud may send "0", which bool() would read as online
        return bool(device) and as_bool(device.get("connected")) is True

    @property
    def device_info(self) -> DeviceInfo:
        device = self._get_device() or {}
        return goodhome_device_info(
            self._device_id, device.get("name") or self._device_name, device.get("state")
        )


@callback
def async_add_devices(
    entry: ConfigEntry,
    coordinator: DataUpdateCoordinator,
    async_add_entities: AddEntitiesCallback,
    build: Callable[[dict], Iterable[Entity]],
) -> None:
    """Add entities for every radiator now, and for radiators that show up later.

    A radiator added in the GoodHome app appears at the next poll, without
    reloading the integration.
    """
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [d for d in coordinator.data or [] if d["id"] not in known]
        if not new:
            return
        known.update(d["id"] for d in new)
        async_add_entities([entity for device in new for entity in build(device)])

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
