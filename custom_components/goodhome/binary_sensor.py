"""GoodHome Binary Sensor Platform."""
import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity import GoodHomeDeviceMixin, async_add_devices

_LOGGER = logging.getLogger(__name__)

# (type, clé de traduction, classe)
BINARY_SENSORS = [
    ("connectivity", "connectivity", BinarySensorDeviceClass.CONNECTIVITY),
    ("self_learning_improve", "self_learning_improve", None),  # Lecture seule
    ("problem", "problem", BinarySensorDeviceClass.PROBLEM),  # faultSystem
]


def _entities(coordinator, api, device):
    return [GoodHomeBinarySensor(coordinator, device, *spec) for spec in BINARY_SENSORS]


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


class GoodHomeBinarySensor(GoodHomeDeviceMixin, CoordinatorEntity, BinarySensorEntity):
    """Representation of a GoodHome Binary Sensor."""

    # Connexion, défaut et apprentissage : rangés dans « Diagnostic »
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    # Gardés dans l'état (templates) mais pas dans l'historique : la base
    # enregistrait ces valeurs, déjà présentes ailleurs, à chaque actualisation.
    _unrecorded_attributes = frozenset({"self_learning_days", "self_learning_enabled"})
    
    def __init__(self, coordinator, device, sensor_type, translation_key, device_class):
        """Initialize the binary sensor."""
        super().__init__(coordinator)
        self._device_id = device["id"]
        self._device_name = device["name"]
        self._sensor_type = sensor_type
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{sensor_type}"
        self._attr_device_class = device_class
        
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
        if self._sensor_type == "connectivity":
            return True
        device = self._get_device()
        if device:
            return device.get("connected", False)
        return False
    
    @property
    def is_on(self):
        """Return true if the binary sensor is on."""
        device = self._get_device()
        if device:
            if self._sensor_type == "connectivity":
                return device.get("connected", False)
            elif self._sensor_type == "self_learning_improve":
                if device.get("state"):
                    return device["state"].get("selfLearningImprove", False)
            elif self._sensor_type == "problem":
                if device.get("state"):
                    # null ou absent = pas de défaut
                    return bool(device["state"].get("faultSystem"))
        return False
    
    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            attrs = {}
            
            if self._sensor_type == "self_learning_improve":
                attrs["self_learning_days"] = state.get("selfLearningCountDay")
                attrs["self_learning_enabled"] = state.get("selfLearning", False)
            elif self._sensor_type == "problem":
                attrs["fault_code"] = state.get("faultSystem")
                
            return attrs
        return {}
