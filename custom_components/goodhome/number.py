"""Support for GoodHome Number entities."""
import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .entity import GoodHomeConfirmMixin, GoodHomeEntity, async_add_devices

_LOGGER = logging.getLogger(__name__)

# (API parameter, translation key, icon)
SETPOINTS = [
    ("comfTemp", "comfort_temperature", "mdi:home-thermometer"),
    ("ecoTemp", "eco_temperature", "mdi:leaf"),
    ("antifTemp", "antifreeze_temperature", "mdi:snowflake"),
]


def _entities(coordinator, api, device):
    return [GoodHomeTemperatureNumber(coordinator, api, device, *spec) for spec in SETPOINTS]


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the platform (config entry); radiators added later appear on their own."""
    coordinator, api = entry.runtime_data.coordinator, entry.runtime_data.api
    async_add_devices(
        entry, coordinator, async_add_entities, lambda device: _entities(coordinator, api, device)
    )


class GoodHomeTemperatureNumber(GoodHomeConfirmMixin, GoodHomeEntity, NumberEntity):
    """Representation of a GoodHome Temperature Number."""

    # Radiator settings: listed under "Configuration" on the device page
    _attr_entity_category = EntityCategory.CONFIG
    # Kept in the state (templates) but out of the history: the database
    # recorded these values, already available elsewhere, on every refresh.
    _unrecorded_attributes = frozenset({"parameter", "target_temp", "current_temp", "description"})
    
    def __init__(self, coordinator, api, device, parameter_name, translation_key, icon):
        """Initialize the number."""
        super().__init__(coordinator, device)
        self._api = api
        self._parameter_name = parameter_name
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{parameter_name}"
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
        self._attr_mode = NumberMode.BOX
        self._attr_native_step = 0.5
        
        # Same limits for every setpoint: 7-30 °C
        self._attr_native_min_value = 7.0
        self._attr_native_max_value = 30.0
        
        self._optimistic_value = None
        
    
    
    @property
    def native_value(self):
        """Return the current value."""
        # Use the optimistic value while a command is pending
        if self._optimistic_value is not None:
            return self._optimistic_value
        
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            return state.get(self._parameter_name)
        return None
    
    async def async_set_native_value(self, value: float) -> None:
        """Set new temperature value."""
        # HA checks min/max but not the step: 19.25 would be sent as 19.2
        # and never confirmed. Snap to the 0.5 °C step the radiator uses.
        value = round(float(value) * 2) / 2
        self._async_cancel_confirmation()
        self._optimistic_value = value
        self.async_write_ha_state()

        success = await self._api.set_setpoint(self._device_id, self._parameter_name, value)
        if not success:
            self._optimistic_value = None
            self.async_write_ha_state()
            raise HomeAssistantError(
                f"GoodHome did not accept {self._parameter_name}={value}"
            )

        def check():
            device = self._get_device()
            if not device or not device.get("state"):
                return False
            current = device["state"].get(self._parameter_name)
            return current is not None and abs(current - value) < 0.05

        self._async_confirm_in_background(
            check, f"{self.entity_id} -> {value}", self._clear_optimistic_value
        )

    def _clear_optimistic_value(self):
        self._optimistic_value = None

    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            attrs = {
                "parameter": self._parameter_name,
                "target_temp": state.get("targetTemp"),
                "current_temp": state.get("currentTemp"),
            }
            
            # Context for the user
            if self._parameter_name == "comfTemp":
                attrs["description"] = "Setpoint in comfort mode"
            elif self._parameter_name == "ecoTemp":
                attrs["description"] = "Setpoint in energy-saving mode"
            elif self._parameter_name == "antifTemp":
                attrs["description"] = "Setpoint in frost protection mode (Off)"
                
            return attrs
        return {}
