"""GoodHome Switch Platform."""
import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity import GoodHomeConfirmMixin, GoodHomeDeviceMixin, as_bool, async_add_devices

_LOGGER = logging.getLogger(__name__)

# (paramètre API, clé de traduction, icône)
SWITCHES = [
    ("window", "window", "mdi:window-open-variant"),  # Détection de fenêtre ouverte
    ("occupancyStatus", "occupancy_status", "mdi:account-check"),  # Capteur de présence
    ("selfLearning", "self_learning", "mdi:school"),  # Auto-apprentissage
    ("noprog", "manual_mode", "mdi:hand-back-right"),  # Mode manuel
]


def _entities(coordinator, api, device):
    return [GoodHomeSwitch(coordinator, api, device, *spec) for spec in SWITCHES]


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the platform (YAML config)."""
    coordinator = hass.data[DOMAIN]["coordinator"]
    api = hass.data[DOMAIN]["api"]
    async_add_entities(
        [entity for device in coordinator.data for entity in _entities(coordinator, api, device)]
    )


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the platform (config entry); radiators added later appear on their own."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator, api = runtime["coordinator"], runtime["api"]
    async_add_devices(
        entry, coordinator, async_add_entities, lambda device: _entities(coordinator, api, device)
    )


class GoodHomeSwitch(GoodHomeDeviceMixin, GoodHomeConfirmMixin, CoordinatorEntity, SwitchEntity):
    """Representation of a GoodHome Switch."""

    # Réglages du radiateur : rangés dans « Configuration » sur la page de l'appareil
    _attr_entity_category = EntityCategory.CONFIG
    # Gardés dans l'état (templates) mais pas dans l'historique : la base
    # enregistrait ces valeurs, déjà présentes ailleurs, à chaque actualisation.
    _unrecorded_attributes = frozenset({
        "window_timeout_minutes", "self_learning_improve", "self_learning_days", "description",
    })
    
    def __init__(self, coordinator, api, device, parameter_name, translation_key, icon):
        """Initialize the switch."""
        super().__init__(coordinator)
        self._api = api
        self._device_id = device["id"]
        self._device_name = device["name"]
        self._parameter_name = parameter_name
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{parameter_name}"
        self._attr_icon = icon
        # Pas de assumed_state pour avoir un vrai toggle comme Hue
        # On gère l'état optimiste différemment
        self._optimistic_state = None  # État local temporaire
        
    def _get_device(self):
        """Get device from coordinator data."""
        for device in self.coordinator.data:
            if device["id"] == self._device_id:
                return device
        return None
    
    @property
    def available(self):
        """Return True if entity is available."""
        # Dernière interrogation du cloud échouée : ne pas afficher des valeurs périmées
        if not super().available:
            return False
        device = self._get_device()
        if device:
            return device.get("connected", False)
        return False
    
    @property
    def is_on(self):
        """Return true if the switch is on."""
        # Si on a un état optimiste (commande récente), l'utiliser
        if self._optimistic_state is not None:
            return self._optimistic_state
        
        # Sinon, utiliser l'état de l'API
        return self._api_value() is True
    
    async def async_turn_on(self, **kwargs):
        """Turn the switch on."""
        await self._async_set_state(True)

    async def async_turn_off(self, **kwargs):
        """Turn the switch off."""
        await self._async_set_state(False)

    def _api_value(self):
        """Return the switch state reported by the cloud, or None if unknown."""
        device = self._get_device()
        if not device or not device.get("state"):
            return None
        return as_bool(device["state"].get(self._parameter_name))

    def _clear_optimistic_state(self):
        self._optimistic_state = None

    async def _async_set_state(self, value: bool):
        """Send the new state, show it at once and confirm it in the background."""
        self._async_cancel_confirmation()
        self._optimistic_state = value
        self.async_write_ha_state()

        success = await self.hass.async_add_executor_job(
            self._api.set_parameter, self._device_id, self._parameter_name, value
        )
        if not success:
            self._optimistic_state = None
            self.async_write_ha_state()
            raise HomeAssistantError(
                f"GoodHome did not accept {self._parameter_name}={value}"
            )

        self._async_confirm_in_background(
            lambda: self._api_value() is value,
            f"{self.entity_id} -> {value}",
            self._clear_optimistic_state,
        )

    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            attrs = {}
            
            # Ajouter des informations contextuelles selon le switch
            if self._parameter_name == "window":
                attrs["window_timeout_minutes"] = state.get("windowTimeOut")
                attrs["description"] = "Enable/disable automatic open window detection based on temperature drop"
            elif self._parameter_name == "occupancyStatus":
                attrs["description"] = "Enable/disable occupancy consideration for heating control"
            elif self._parameter_name == "selfLearning":
                attrs["self_learning_improve"] = state.get("selfLearningImprove")
                attrs["self_learning_days"] = state.get("selfLearningCountDay")
                attrs["description"] = "Enable/disable auto-learning mode (requires occupancyStatus enabled)"
            elif self._parameter_name == "noprog":
                attrs["description"] = "Manual mode (on) or Auto mode with scheduling (off)"
                
            return attrs
        return {}
