"""GoodHome Sensor Platform."""
import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory

from .const import CONF_POWER_OVERRIDES, DOMAIN
from .entity import GoodHomeEntity, async_add_devices, rated_power_watts

_LOGGER = logging.getLogger(__name__)

_C = UnitOfTemperature.CELSIUS
_T = SensorDeviceClass.TEMPERATURE
_M = SensorStateClass.MEASUREMENT

# (type, translation key, unit, device class, state class, category)
SENSORS = [
    ("temperature", "current_temp", _C, _T, _M, None),
    ("target_temperature", "target_temp", _C, _T, _M, None),
    ("humidity", "humidity", PERCENTAGE, SensorDeviceClass.HUMIDITY, _M, None),
    ("comfort_temp", "comfort_temp", _C, _T, None, None),
    ("eco_temp", "eco_temp", _C, _T, None, None),
    ("antifreeze_temp", "antifreeze_temp", _C, _T, None, None),
    # Heating duty cycle
    ("duty_cycle", "duty_cycle", PERCENTAGE, SensorDeviceClass.POWER_FACTOR, _M, None),
    # Computed: duty cycle × rated power
    ("power_consumption", "power_consumption", "W", SensorDeviceClass.POWER, _M, None),
    ("device_info", "device_info", None, None, None, EntityCategory.DIAGNOSTIC),
    # 14-day self-learning period
    ("self_learning_days", "self_learning_days", "d", None, None, EntityCategory.DIAGNOSTIC),
]

# Duplicates of the (adjustable) number entities: disabled on new installs
DISABLED_BY_DEFAULT = {"comfort_temp", "eco_temp", "antifreeze_temp"}


def _entities(coordinator, api, device, power_overrides=None):
    entities = [GoodHomeSensor(coordinator, device, *spec) for spec in SENSORS]
    for entity in entities:
        entity._power_override = (power_overrides or {}).get(device["id"])
        if entity._sensor_type in DISABLED_BY_DEFAULT:
            entity._attr_entity_registry_enabled_default = False
    return entities


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the platform (config entry); radiators added later appear on their own."""
    coordinator, api = entry.runtime_data.coordinator, entry.runtime_data.api
    power_overrides = entry.options.get(CONF_POWER_OVERRIDES)
    async_add_devices(
        entry,
        coordinator,
        async_add_entities,
        lambda device: _entities(coordinator, api, device, power_overrides),
    )


class GoodHomeSensor(GoodHomeEntity, SensorEntity):
    """Representation of a GoodHome Sensor."""

    # Rated power set in the options (W), None = read from the model
    _power_override: int | None = None

    # Kept in the state (templates) but out of the history: the database
    # recorded these values, already available elsewhere, on every refresh.
    _unrecorded_attributes = frozenset({
        "device_type", "power_watts", "power_source", "firmware_version", "hardware_version",
        "code_name", "room_name", "fault_system", "window_timeout", "override_time",
        "self_learning", "self_learning_improve", "self_learning_days", "connected",
        "device_id", "antifreeze_temp", "override_temp",
    })
    
    def __init__(
        self,
        coordinator,
        device,
        sensor_type,
        translation_key,
        unit,
        device_class,
        state_class,
        entity_category=None,
    ):
        """Initialize the sensor."""
        super().__init__(coordinator, device)
        self._sensor_type = sensor_type
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{sensor_type}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        self._attr_entity_category = entity_category
        
    
    
    @property
    def native_value(self):
        """Return the state of the sensor."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            if self._sensor_type == "temperature":
                return state.get("currentTemp")
            elif self._sensor_type == "target_temperature":
                return state.get("targetTemp")
            elif self._sensor_type == "humidity":
                return state.get("humidity")
            elif self._sensor_type == "eco_temp":
                return state.get("ecoTemp")
            elif self._sensor_type == "comfort_temp":
                return state.get("comfTemp")
            elif self._sensor_type == "antifreeze_temp":
                return state.get("antifTemp")
            elif self._sensor_type == "duty_cycle":
                return state.get("dutyCycle")
            elif self._sensor_type == "power_consumption":
                # Power draw: duty_cycle (%) * rated power (W)
                duty_cycle = state.get("dutyCycle", 0)
                # Power from the options, else read from the model
                power_watts = rated_power_watts(state, self._power_override)

                # With both the power and the duty cycle, compute the draw
                if power_watts is not None and duty_cycle is not None:
                    # duty_cycle is a percentage, so divide by 100
                    return round((duty_cycle / 100.0) * power_watts, 1)
                # Unknown power: report unknown rather than a false 0 W in the energy data
                return None
            elif self._sensor_type == "device_info":
                # Text summary
                fw_ver = state.get("fwVer", "Unknown")
                hw_ver = state.get("HwVer", "Unknown")
                return f"FW: {fw_ver} | HW: {hw_ver}"
            elif self._sensor_type == "self_learning_days":
                # Auto-learning day counter (14-day learning period)
                return state.get("selfLearningCountDay")
        return None
    
    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            
            # Attributes specific to the device_info sensor
            if self._sensor_type == "device_info":
                code_name = state.get("codeName", "")
                attrs = {
                    "device_type": device.get("type"),
                    "power_watts": rated_power_watts(state, self._power_override),
                    "power_source": "options" if self._power_override else "model",
                    "firmware_version": state.get("fwVer"),
                    "hardware_version": state.get("HwVer"),
                    "code_name": code_name,
                    "room_name": state.get("roomName"),
                    "fault_system": state.get("faultSystem"),
                    "window_timeout": state.get("windowTimeOut"),
                    "override_time": state.get("overrideTime"),
                    "self_learning_days": state.get("selfLearningCountDay"),
                    "connected": device.get("connected", False),
                    "device_id": self._device_id,
                }
                return attrs
            
            # Common attributes for the other sensors
            return {
                "firmware_version": state.get("fwVer"),
                "hardware_version": state.get("HwVer"),
                "code_name": state.get("codeName"),
                "room_name": state.get("roomName"),
                "self_learning": state.get("selfLearning"),
                "self_learning_improve": state.get("selfLearningImprove"),
                "self_learning_days": state.get("selfLearningCountDay"),
                "antifreeze_temp": state.get("antifTemp"),
                "override_temp": state.get("overrideTemp"),
                "override_time": state.get("overrideTime"),
                "window_timeout": state.get("windowTimeOut"),
                "fault_system": state.get("faultSystem"),
            }
        return {}
