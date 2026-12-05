"""GoodHome Climate Platform."""
import logging
import asyncio
from datetime import timedelta

import voluptuous as vol

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
    PRESET_AWAY,
    PRESET_COMFORT,
    PRESET_ECO,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.util import dt as dt_util

from .const import DEBOUNCE_DELAY, DOMAIN
from .entity import GoodHomeConfirmMixin, GoodHomeEntity, as_bool, async_add_devices

_LOGGER = logging.getLogger(__name__)

PRESET_MANUAL = "manual"
PRESET_MODES = [PRESET_COMFORT, PRESET_ECO, PRESET_MANUAL, PRESET_AWAY]

# Schedule modes (used when the cloud does not send noprog)
SCHEDULE_TARGET_MODES = (4, 30, 60, 61)

# As in ESPHome_GoodHome: noprog (manual mode) picks between HEAT and AUTO,
# targetMode 3 (frost protection) is OFF, and targetMode 0 hands back to the schedule.
HVAC_PARAMETERS = {
    HVACMode.OFF: {"noprog": True, "targetMode": 3},  # Manual frost protection
    HVACMode.HEAT: {"noprog": True, "targetMode": 1},  # Manual comfort
    HVACMode.AUTO: {"noprog": False, "targetMode": 0},  # Back to the schedule
}

# Short absence (targetMode 12) lasts until overrideTime
SERVICE_SET_SHORT_ABSENCE = "set_short_absence"
ATTR_DURATION = "duration"
SHORT_ABSENCE_MODE = 12
MAX_SHORT_ABSENCE = timedelta(days=7)


def _short_absence_duration(value) -> timedelta:
    duration = cv.positive_time_period(value)
    if not timedelta(minutes=1) <= duration <= MAX_SHORT_ABSENCE:
        raise vol.Invalid("duration must be between 1 minute and 7 days")
    return duration


def _cloud_time(moment) -> str:
    """UTC time in the cloud's format, e.g. 2026-12-05T18:30:00.000Z."""
    return dt_util.as_utc(moment).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _entities(coordinator, api, device):
    return [GoodHomeClimate(coordinator, api, device)]


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the platform (config entry); radiators added later appear on their own."""
    coordinator, api = entry.runtime_data.coordinator, entry.runtime_data.api
    async_add_devices(
        entry, coordinator, async_add_entities, lambda device: _entities(coordinator, api, device)
    )
    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_SET_SHORT_ABSENCE,
        {vol.Required(ATTR_DURATION): _short_absence_duration},
        "async_set_short_absence",
    )


class GoodHomeClimate(GoodHomeConfirmMixin, GoodHomeEntity, ClimateEntity):
    """Representation of a GoodHome Climate device."""

    _attr_translation_key = "thermostat"
    _controls_mode = True
    # Kept in the state (templates) but out of the history: the database
    # recorded these values, already available elsewhere, on every refresh.
    _unrecorded_attributes = frozenset({
        "humidity", "window_open", "occupancy", "duty_cycle", "eco_temperature",
        "comfort_temperature", "antifreeze_temperature", "override_temperature",
        "override_time", "self_learning", "self_learning_improve", "self_learning_days",
        "firmware_version", "hardware_version", "code_name", "room_name",
        "window_timeout", "fault_system", "temperature_range", "temperature_color",
    })
    
    # Home Assistant 2026.12 renamed the temperature members to native_*, and
    # drops the old names in 2027.11. Both are set: a class that provides the
    # native names gets no deprecation warning, and older versions (down to the
    # minimum in hacs.json) only know the old names. Values are in °C either way.
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = PRESET_MODES
    _attr_min_temp = 7
    _attr_max_temp = 30
    _attr_target_temperature_step = 0.5
    
    def __init__(self, coordinator, api, device):
        """Initialize the climate device."""
        super().__init__(coordinator, device)
        self._api = api
        self._attr_name = device["name"]
        self._attr_unique_id = f"goodhome_climate_{device['id']}"
        self._debounce_task = None
        self._pending_temperature = None
        self._pending_hvac_mode = None
        self._pending_preset_mode = None
        
    
    
    @property
    def native_current_temperature(self):
        """Return the current temperature."""
        device = self._get_device()
        if device and device.get("state"):
            return device["state"].get("currentTemp")
        return None

    current_temperature = native_current_temperature  # before HA 2026.12
    
    @property
    def current_humidity(self):
        """Return the current humidity."""
        device = self._get_device()
        if device and device.get("state"):
            humidity = device["state"].get("humidity")
            if humidity is not None:
                return humidity
        return None
    
    @property
    def native_target_temperature(self):
        """Return the temperature we try to reach."""
        # Show a pending temperature right away
        if self._pending_temperature is not None:
            return self._pending_temperature

        device = self._get_device()
        if device and device.get("state"):
            return device["state"].get("targetTemp")
        return None

    target_temperature = native_target_temperature  # before HA 2026.12
    
    @property
    def hvac_mode(self):
        """Return hvac operation ie. heat, cool mode."""
        # Show a pending mode right away
        if self._pending_hvac_mode is not None:
            return self._pending_hvac_mode
        
        return self._device_hvac_mode() or HVACMode.HEAT

    def _device_hvac_mode(self) -> HVACMode | None:
        """HVAC mode reported by the cloud, without the optimistic state."""
        device = self._get_device()
        if not device or not device.get("state"):
            return None
        state = device["state"]
        target_mode = state.get("targetMode")
        if target_mode == 3:  # Manual frost protection
            return HVACMode.OFF
        manual = as_bool(state.get("noprog"))
        if manual is None:
            manual = target_mode not in SCHEDULE_TARGET_MODES
        return HVACMode.HEAT if manual else HVACMode.AUTO

    @property
    def hvac_action(self) -> HVACAction | None:
        """Heating while the radiator draws power (duty cycle above 0)."""
        device = self._get_device()
        duty_cycle = (device.get("state") or {}).get("dutyCycle") if device else None
        if duty_cycle is None:
            return None
        if duty_cycle > 0:
            return HVACAction.HEATING
        return HVACAction.OFF if self.hvac_mode == HVACMode.OFF else HVACAction.IDLE
    
    @property
    def preset_mode(self):
        """Return the current preset mode."""
        # Show a pending preset right away
        if self._pending_preset_mode is not None:
            return self._pending_preset_mode
        
        device = self._get_device()
        if device and device.get("state"):
            mode = device["state"].get("targetMode", 1)
            # Reverse mapping, as in ESPHome_GoodHome
            if mode in [9, 60]:  # Forced comfort or auto comfort
                return PRESET_COMFORT
            elif mode in [4, 10, 30, 61]:  # Schedule frost, forced eco, auto eco after absence, auto eco
                return PRESET_ECO
            elif mode in [1, 2, 3, 8, 70]:  # Manual modes
                return PRESET_MANUAL
            elif mode in [5, 12]:  # Absence (long or short)
                return PRESET_AWAY
        return PRESET_MANUAL
    
    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            
            # Temperature range, for colouring
            target_temp = state.get("targetTemp")
            if target_temp is None:
                temp_range = None
                temp_color = None
            elif target_temp <= 12.5:
                temp_range = "cold"  # Blue
                temp_color = "#2196F3"
            elif target_temp <= 19.5:
                temp_range = "medium"  # Green
                temp_color = "#4CAF50"
            else:
                temp_range = "hot"  # Red/orange
                temp_color = "#FF5722"
            
            # Why the radiator is in eco
            target_mode = state.get("targetMode", 0)
            eco_reason = None
            if target_mode == 2:
                eco_reason = "manual"  # Manual eco
            elif target_mode == 30:
                eco_reason = "absence"  # Automatic eco after 20+ min without presence
            elif target_mode in (4, 61):
                eco_reason = "schedule"  # Energy-saving period of the schedule (frost or eco)
            
            return {
                "humidity": state.get("humidity"),
                "window_open": state.get("window", False),
                "occupancy": state.get("occupancyStatus", False),
                "duty_cycle": state.get("dutyCycle"),
                "eco_temperature": state.get("ecoTemp"),
                "comfort_temperature": state.get("comfTemp"),
                "antifreeze_temperature": state.get("antifTemp"),
                "override_temperature": state.get("overrideTemp"),
                "override_time": state.get("overrideTime"),
                "self_learning": state.get("selfLearning"),
                "self_learning_improve": state.get("selfLearningImprove"),
                "self_learning_days": state.get("selfLearningCountDay"),
                "eco_reason": eco_reason,  # Why eco (manual/absence/schedule)
                "firmware_version": state.get("fwVer"),
                "hardware_version": state.get("HwVer"),
                "code_name": state.get("codeName"),
                "room_name": state.get("roomName"),
                "window_timeout": state.get("windowTimeOut"),
                "fault_system": state.get("faultSystem"),
                "temperature_range": temp_range,
                "temperature_color": temp_color,
            }
        return {}
    
    def _set_pending(self, temperature=None, hvac_mode=None, preset_mode=None):
        """Replace any pending optimistic state: the newest command wins."""
        self._pending_temperature = temperature
        self._pending_hvac_mode = hvac_mode
        self._pending_preset_mode = preset_mode

    def _target_mode_is(self, mode) -> bool:
        device = self._get_device()
        return bool(device and device.get("state") and device["state"].get("targetMode") == mode)

    async def async_set_temperature(self, **kwargs):
        """Set new target temperature with debounce."""
        # climate.set_temperature may also carry an hvac_mode: HA passes it
        # through as is, and it is up to the entity to apply it.
        hvac_mode = kwargs.get(ATTR_HVAC_MODE)
        if hvac_mode is not None:
            await self.async_set_hvac_mode(hvac_mode)
            if hvac_mode == HVACMode.OFF:
                return  # Frost protection: the radiator uses its own setpoint
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return

        # Cancel the previous command (pending debounce or confirmation)
        if self._debounce_task is not None:
            self._debounce_task.cancel()
        self._async_cancel_confirmation()
        # The override (targetMode 8) also changes the mode shown elsewhere
        self._async_announce_mode_command()

        # Show the new value right away
        # (keeping the mode requested in the same call, if any)
        self._set_pending(
            temperature=temperature,
            hvac_mode=self._pending_hvac_mode if hvac_mode is not None else None,
        )
        self.async_write_ha_state()

        self._debounce_task = self.hass.async_create_background_task(
            self._debounced_set_temperature(temperature),
            name=f"goodhome set temperature {self.entity_id}",
        )

    async def _debounced_set_temperature(self, temperature):
        """Set temperature after debounce delay."""
        await asyncio.sleep(DEBOUNCE_DELAY)
        _LOGGER.debug("Setting temperature to %s after debounce", temperature)

        success = await self._api.set_temperature(self._device_id, temperature)
        if not success:
            # The service call has already returned: all we can do is log
            _LOGGER.error("GoodHome did not accept temperature %s for %s", temperature, self.entity_id)
            self._set_pending()
            self.async_write_ha_state()
            return

        def check_temperature():
            device = self._get_device()
            if device and device.get("state"):
                current_target = device["state"].get("targetTemp")
                return current_target is not None and abs(current_target - temperature) < 0.1
            return False

        self._async_confirm_in_background(
            check_temperature, f"{self.entity_id} temperature {temperature}", self._set_pending
        )

    async def _async_send(self, send, check, description: str) -> None:
        """Send a command and confirm it in the background."""
        success = await send()
        if not success:
            self._set_pending()
            self.async_write_ha_state()
            raise HomeAssistantError(f"GoodHome did not accept {description}")

        self._async_confirm_in_background(check, f"{self.entity_id} {description}", self._set_pending)

    async def _async_send_mode(self, mode: int, description: str) -> None:
        """Send a targetMode and confirm it in the background."""
        await self._async_send(
            lambda: self._api.set_mode(self._device_id, mode),
            lambda: self._target_mode_is(mode),
            description,
        )

    def _cancel_pending_commands(self) -> None:
        if self._debounce_task is not None:
            self._debounce_task.cancel()
            self._debounce_task = None
        self._async_cancel_confirmation()
        self._async_announce_mode_command()

    def _async_drop_pending(self) -> None:
        # A temperature still waiting for its debounce would land after the
        # other entity's mode and undo it (it sends targetMode 8): drop it too.
        if self._debounce_task is not None:
            self._debounce_task.cancel()
            self._debounce_task = None
        self._set_pending()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode):
        """Set new target hvac mode."""
        parameters = HVAC_PARAMETERS.get(hvac_mode)
        if parameters is None:
            raise HomeAssistantError(f"Unsupported HVAC mode: {hvac_mode}")

        # Optimistic state: show the new mode right away
        self._cancel_pending_commands()
        self._set_pending(hvac_mode=hvac_mode)
        self.async_write_ha_state()

        await self._async_send(
            lambda: self._api.set_parameters(self._device_id, parameters),
            lambda: self._device_hvac_mode() == hvac_mode,
            f"HVAC mode {hvac_mode}",
        )

    async def async_turn_on(self) -> None:
        """Turn on = back to the radiator's own schedule.

        HA's default would pick HEAT, i.e. manual comfort with no end time.
        """
        await self.async_set_hvac_mode(HVACMode.AUTO)

    async def async_turn_off(self) -> None:
        """Turn off = manual frost protection."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_preset_mode(self, preset_mode: str):
        """Set new preset mode."""
        # Simplified mapping for the common presets
        # For full control, use the select.target_mode entity
        mode_map = {
            PRESET_COMFORT: 9,   # Forced comfort (then back to auto)
            PRESET_ECO: 10,      # Forced eco (then back to auto)
            PRESET_MANUAL: 1,    # Manual comfort
            PRESET_AWAY: 5,      # Long absence
        }
        mode = mode_map.get(preset_mode, 1)

        # Optimistic state: show the new preset right away
        self._cancel_pending_commands()
        self._set_pending(preset_mode=preset_mode)
        self.async_write_ha_state()

        await self._async_send_mode(mode, f"preset {preset_mode}")

    async def async_set_short_absence(self, duration: timedelta) -> None:
        """Short absence for a given time, then the radiator goes back to its mode."""
        until = _cloud_time(dt_util.utcnow() + duration)

        # Optimistic state: show the new preset right away
        self._cancel_pending_commands()
        self._set_pending(preset_mode=PRESET_AWAY)
        self.async_write_ha_state()

        await self._async_send(
            lambda: self._api.set_parameters(
                self._device_id, {"overrideTime": until, "targetMode": SHORT_ABSENCE_MODE}
            ),
            lambda: self._target_mode_is(SHORT_ABSENCE_MODE),
            f"short absence until {until}",
        )

    async def async_will_remove_from_hass(self) -> None:
        if self._debounce_task is not None:
            self._debounce_task.cancel()
        await super().async_will_remove_from_hass()
