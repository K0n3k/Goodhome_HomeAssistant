"""GoodHome Integration pour Home Assistant."""
import logging
from datetime import timedelta

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.helpers import config_validation as cv, device_registry as dr, discovery

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
from .entity import goodhome_device_info
from .goodhome_api import GoodHomeAPI, GoodHomeAuthError, GoodHomeError

_LOGGER = logging.getLogger(__name__)

DOMAIN = "goodhome"

# Configuration YAML historique (l'interface reste la voie recommandée)
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional("email"): cv.string,
                vol.Optional("password"): cv.string,
                vol.Optional("user_id"): cv.string,
                vol.Optional("token"): cv.string,
            },
            extra=vol.ALLOW_EXTRA,
        )
    },
    extra=vol.ALLOW_EXTRA,
)

SERVICE_IDENTIFY_DEVICE = "identify_device"
ATTR_DEVICE_ID = "device_id"
IDENTIFY_SCHEMA = vol.Schema({vol.Required(ATTR_DEVICE_ID): cv.string})

PLATFORMS = [Platform.CLIMATE, Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.SELECT, Platform.NUMBER]


def _create_coordinator(
    hass: HomeAssistant, api: GoodHomeAPI, scan_interval: int = DEFAULT_SCAN_INTERVAL
) -> DataUpdateCoordinator:
    """Create the coordinator polling the GoodHome cloud."""

    async def async_update_data():
        """Fetch data from API."""
        try:
            return await hass.async_add_executor_job(api.get_devices)
        except GoodHomeAuthError as err:
            # Mot de passe changé : HA propose de saisir le nouveau (flux reauth)
            raise ConfigEntryAuthFailed(f"GoodHome rejected the credentials: {err}") from err
        except GoodHomeError as err:
            raise UpdateFailed(f"Error communicating with GoodHome: {err}") from err

    return DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=DOMAIN,
        update_method=async_update_data,
        update_interval=timedelta(seconds=scan_interval),
    )


def _runtimes(hass: HomeAssistant):
    """Yield (coordinator, api) for the YAML setup and every loaded entry."""
    data = hass.data.get(DOMAIN, {})
    if "coordinator" in data:  # configuration YAML
        yield data["coordinator"], data["api"]
    for runtime in data.values():
        if isinstance(runtime, dict) and "coordinator" in runtime:
            yield runtime["coordinator"], runtime["api"]


async def _async_identify_device(hass: HomeAssistant, call: ServiceCall) -> None:
    """Make a radiator blink. Only ids of known radiators are sent to the cloud."""
    device_id = call.data[ATTR_DEVICE_ID]
    for coordinator, api in _runtimes(hass):
        if any(device["id"] == device_id for device in coordinator.data or []):
            if not await hass.async_add_executor_job(api.identify_device, device_id):
                raise HomeAssistantError(f"GoodHome did not accept identify for {device_id}")
            return
    raise ServiceValidationError(f"Unknown GoodHome device: {device_id}")


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the GoodHome component from yaml configuration."""
    hass.data.setdefault(DOMAIN, {})

    # Enregistré ici pour que le service existe aussi avec la configuration par l'interface
    async def async_identify_device(call: ServiceCall) -> None:
        await _async_identify_device(hass, call)

    hass.services.async_register(
        DOMAIN, SERVICE_IDENTIFY_DEVICE, async_identify_device, schema=IDENTIFY_SCHEMA
    )

    if DOMAIN not in config:
        return True

    conf = config[DOMAIN]
    user_id = conf.get("user_id")
    token = conf.get("token")
    email = conf.get("email")
    password = conf.get("password")

    if not ((user_id and token) or (email and password)):
        return True

    api = GoodHomeAPI(user_id, token, email, password)

    # Si email/password fournis, obtenir un nouveau token
    if email and password and not token:
        try:
            await hass.async_add_executor_job(api.login)
        except GoodHomeError as err:
            _LOGGER.error("GoodHome login failed: %s", err)
            return False

    coordinator = _create_coordinator(hass, api)

    # Pour une configuration YAML, utiliser async_refresh au lieu de async_config_entry_first_refresh
    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        _LOGGER.error("Could not fetch GoodHome devices, check the logs and restart Home Assistant")
        return False

    hass.data[DOMAIN]["coordinator"] = coordinator
    hass.data[DOMAIN]["api"] = api

    # Charger les plateformes
    for platform in PLATFORMS:
        hass.async_create_task(
            discovery.async_load_platform(hass, platform, DOMAIN, {}, config)
        )

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up GoodHome from a config entry."""
    email = entry.data.get("email")
    password = entry.data.get("password")
    user_id = entry.data.get("user_id")
    token = entry.data.get("token")

    # Priorité à email/password si disponibles
    if email and password:
        api = GoodHomeAPI(None, None, email, password)
        try:
            await hass.async_add_executor_job(api.login)
        except GoodHomeAuthError as err:
            # HA lance le flux reauth : l'utilisateur saisit son nouveau mot de passe
            raise ConfigEntryAuthFailed(f"GoodHome rejected the credentials: {err}") from err
        except GoodHomeError as err:
            raise ConfigEntryNotReady(f"Cannot reach GoodHome: {err}") from err
    else:
        api = GoodHomeAPI(user_id, token)

    coordinator = _create_coordinator(
        hass, api, entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )

    # Lève ConfigEntryNotReady (HA réessaiera) si le cloud ne répond pas
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "api": api,
        "options": dict(entry.options),
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    entry.async_on_unload(
        coordinator.async_add_listener(lambda: _async_sync_device_versions(hass, coordinator))
    )

    return True


@callback
def _async_sync_device_versions(hass: HomeAssistant, coordinator: DataUpdateCoordinator) -> None:
    """Keep model and firmware on the device page current (HA reads them only once)."""
    registry = dr.async_get(hass)
    for device in coordinator.data or []:
        registered = registry.async_get_device(identifiers={(DOMAIN, device["id"])})
        if registered is None:
            continue  # créé quand ses entités sont ajoutées
        info = goodhome_device_info(device["id"], device["name"], device.get("state"))
        changes = {
            key: info[key]
            for key in ("model", "sw_version", "hw_version")
            if info.get(key) is not None and getattr(registered, key) != info[key]
        }
        if changes:
            registry.async_update_device(registered.id, **changes)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting a radiator from HA once it is gone from the GoodHome account."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    current = {device["id"] for device in runtime["coordinator"].data or []} if runtime else set()
    return not any(
        domain == DOMAIN and device_id in current for domain, device_id in device_entry.identifiers
    )


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when the options change (poll interval, radiator power)."""
    # Le listener se déclenche aussi quand les données changent (reauth),
    # qui recharge déjà l'entrée de son côté.
    if dict(entry.options) != hass.data[DOMAIN][entry.entry_id]["options"]:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok
