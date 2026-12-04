"""GoodHome Integration pour Home Assistant."""
import logging
from datetime import timedelta

import voluptuous as vol

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    issue_registry as ir,
)
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
from .entity import goodhome_device_info
from .goodhome_api import GoodHomeAPI, GoodHomeAuthError, GoodHomeError
from .models import GoodHomeConfigEntry, GoodHomeData

_LOGGER = logging.getLogger(__name__)

DOMAIN = "goodhome"

# Configuration YAML historique : importée dans une entrée de l'interface au démarrage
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
            return await api.get_devices()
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
    """Yield the runtime data of every loaded entry."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            yield entry.runtime_data


async def _async_identify_device(hass: HomeAssistant, call: ServiceCall) -> None:
    """Make a radiator blink. Only ids of known radiators are sent to the cloud."""
    device_id = call.data[ATTR_DEVICE_ID]
    for runtime in _runtimes(hass):
        if any(device["id"] == device_id for device in runtime.coordinator.data or []):
            if not await runtime.api.identify_device(device_id):
                raise HomeAssistantError(f"GoodHome did not accept identify for {device_id}")
            return
    raise ServiceValidationError(f"Unknown GoodHome device: {device_id}")


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the service and import a YAML configuration, if any."""
    # Enregistré ici pour que le service existe aussi avec la configuration par l'interface
    async def async_identify_device(call: ServiceCall) -> None:
        await _async_identify_device(hass, call)

    hass.services.async_register(
        DOMAIN, SERVICE_IDENTIFY_DEVICE, async_identify_device, schema=IDENTIFY_SCHEMA
    )

    if DOMAIN in config:
        # En tâche de fond : l'import se connecte au cloud, inutile de retarder le démarrage
        hass.async_create_background_task(
            _async_import_yaml(hass, config[DOMAIN]), "goodhome yaml import"
        )
    return True


async def _async_import_yaml(hass: HomeAssistant, conf: dict) -> None:
    """Move a YAML configuration into a config entry, then ask to remove the YAML."""
    email, password = conf.get(CONF_EMAIL), conf.get(CONF_PASSWORD)
    if not (email and password):
        # Jeton seul : impossible à importer, et il expire sans mot de passe
        _create_yaml_issue(hass, "deprecated_yaml_token")
        return

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IMPORT},
        data={CONF_EMAIL: email, CONF_PASSWORD: password},
    )
    if result["type"] is FlowResultType.CREATE_ENTRY or result.get("reason") == "already_configured":
        _create_yaml_issue(hass, "deprecated_yaml")
    else:
        _create_yaml_issue(hass, "deprecated_yaml_import_failed", reason=result.get("reason", "unknown"))


def _create_yaml_issue(hass: HomeAssistant, issue_id: str, **placeholders: str) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=issue_id,
        translation_placeholders=placeholders or None,
    )


async def async_setup_entry(hass: HomeAssistant, entry: GoodHomeConfigEntry) -> bool:
    """Set up GoodHome from a config entry."""
    email = entry.data.get("email")
    password = entry.data.get("password")
    user_id = entry.data.get("user_id")
    token = entry.data.get("token")

    # Session propre à l'entrée (cookies du compte), fermée au déchargement
    session = async_create_clientsession(hass, auto_cleanup=False)
    entry.async_on_unload(session.close)

    # Priorité à email/password si disponibles
    if email and password:
        api = GoodHomeAPI(session, None, None, email, password)
        try:
            await api.login()
        except GoodHomeAuthError as err:
            # HA lance le flux reauth : l'utilisateur saisit son nouveau mot de passe
            raise ConfigEntryAuthFailed(f"GoodHome rejected the credentials: {err}") from err
        except GoodHomeError as err:
            raise ConfigEntryNotReady(f"Cannot reach GoodHome: {err}") from err
    else:
        api = GoodHomeAPI(session, user_id, token)

    coordinator = _create_coordinator(
        hass, api, entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )

    # Lève ConfigEntryNotReady (HA réessaiera) si le cloud ne répond pas
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = GoodHomeData(coordinator, api, dict(entry.options))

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
    hass: HomeAssistant, entry: GoodHomeConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting a radiator from HA once it is gone from the GoodHome account."""
    current = (
        {device["id"] for device in entry.runtime_data.coordinator.data or []}
        if entry.state is ConfigEntryState.LOADED
        else set()
    )
    return not any(
        domain == DOMAIN and device_id in current for domain, device_id in device_entry.identifiers
    )


async def _async_options_updated(hass: HomeAssistant, entry: GoodHomeConfigEntry) -> None:
    """Reload when the options change (poll interval, radiator power)."""
    # Le listener se déclenche aussi quand les données changent (reauth),
    # qui recharge déjà l'entrée de son côté.
    if dict(entry.options) != entry.runtime_data.options:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GoodHomeConfigEntry) -> bool:
    """Unload a config entry (the HTTP session is closed by async_on_unload)."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
