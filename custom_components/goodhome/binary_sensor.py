"""GoodHome Binary Sensor Platform."""
import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .entity import GoodHomeEntity, as_bool, async_add_devices

_LOGGER = logging.getLogger(__name__)

# (type, translation key, device class)
BINARY_SENSORS = [
    ("connectivity", "connectivity", BinarySensorDeviceClass.CONNECTIVITY),
    ("self_learning_improve", "self_learning_improve", None),  # Read only
    ("problem", "problem", BinarySensorDeviceClass.PROBLEM),  # faultSystem
]


def _entities(coordinator, api, device):
    return [GoodHomeBinarySensor(coordinator, device, *spec) for spec in BINARY_SENSORS]


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the platform (config entry); radiators added later appear on their own."""
    coordinator, api = entry.runtime_data.coordinator, entry.runtime_data.api
    async_add_devices(
        entry, coordinator, async_add_entities, lambda device: _entities(coordinator, api, device)
    )


class GoodHomeBinarySensor(GoodHomeEntity, BinarySensorEntity):
    """Representation of a GoodHome Binary Sensor."""

    # Connectivity, fault and learning: listed under "Diagnostic"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    # Kept in the state (templates) but out of the history: the database
    # recorded these values, already available elsewhere, on every refresh.
    _unrecorded_attributes = frozenset({"self_learning_days", "self_learning_enabled"})
    
    def __init__(self, coordinator, device, sensor_type, translation_key, device_class):
        """Initialize the binary sensor."""
        super().__init__(coordinator, device)
        self._sensor_type = sensor_type
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{sensor_type}"
        self._attr_device_class = device_class
        
    
    @property
    def available(self):
        """The connectivity sensor stays available to show that the radiator is offline."""
        if self._sensor_type == "connectivity":
            return self.coordinator.last_update_success
        return super().available
    
    @property
    def is_on(self):
        """Return true if the binary sensor is on."""
        device = self._get_device()
        if device:
            if self._sensor_type == "connectivity":
                return as_bool(device.get("connected")) is True
            elif self._sensor_type == "self_learning_improve":
                if device.get("state"):
                    return as_bool(device["state"].get("selfLearningImprove")) is True
            elif self._sensor_type == "problem":
                if device.get("state"):
                    # null or missing = no fault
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
