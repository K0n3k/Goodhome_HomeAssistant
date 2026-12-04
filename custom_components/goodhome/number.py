"""Support for GoodHome Number entities."""
import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .entity import GoodHomeConfirmMixin

_LOGGER = logging.getLogger(__name__)

async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the GoodHome number platform (YAML config)."""
    coordinator = hass.data["goodhome"]["coordinator"]
    api = hass.data["goodhome"]["api"]
    
    devices = coordinator.data
    entities = []
    
    for device in devices:
        # Comfort Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "comfTemp",
                "comfort_temperature",
                "mdi:home-thermometer",
            )
        )
        # Eco Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "ecoTemp",
                "eco_temperature",
                "mdi:leaf",
            )
        )
        # Antifreeze Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "antifTemp",
                "antifreeze_temperature",
                "mdi:snowflake",
            )
        )
    
    async_add_entities(entities)

async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the GoodHome number platform (config entry)."""
    coordinator = hass.data["goodhome"][entry.entry_id]["coordinator"]
    api = hass.data["goodhome"][entry.entry_id]["api"]
    
    devices = coordinator.data
    entities = []
    
    for device in devices:
        # Comfort Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "comfTemp",
                "comfort_temperature",
                "mdi:home-thermometer",
            )
        )
        # Eco Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "ecoTemp",
                "eco_temperature",
                "mdi:leaf",
            )
        )
        # Antifreeze Temperature
        entities.append(
            GoodHomeTemperatureNumber(
                coordinator,
                api,
                device,
                "antifTemp",
                "antifreeze_temperature",
                "mdi:snowflake",
            )
        )
    
    async_add_entities(entities)

class GoodHomeTemperatureNumber(GoodHomeConfirmMixin, CoordinatorEntity, NumberEntity):
    """Representation of a GoodHome Temperature Number."""
    
    def __init__(self, coordinator, api, device, parameter_name, translation_key, icon):
        """Initialize the number."""
        super().__init__(coordinator)
        self._api = api
        self._device_id = device["id"]
        self._device_name = device["name"]
        self._parameter_name = parameter_name
        self._attr_translation_key = translation_key
        self._attr_has_entity_name = True
        self._attr_unique_id = f"goodhome_{device['id']}_{parameter_name}"
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
        self._attr_mode = NumberMode.BOX
        self._attr_native_step = 0.5
        
        # Limites communes à tous les types de température : 7-30°C
        self._attr_native_min_value = 7.0
        self._attr_native_max_value = 30.0
        
        self._optimistic_value = None
        
    @property
    def device_info(self):
        """Return device info."""
        return {
            "identifiers": {("goodhome", self._device_id)},
            "name": self._device_name,
            "manufacturer": "GoodHome",
            "model": "Thermostat",
        }
    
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
    def native_value(self):
        """Return the current value."""
        # Si on a une valeur optimiste, l'utiliser
        if self._optimistic_value is not None:
            return self._optimistic_value
        
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            return state.get(self._parameter_name)
        return None
    
    async def async_set_native_value(self, value: float) -> None:
        """Set new temperature value."""
        self._async_cancel_confirmation()
        self._optimistic_value = value
        self.async_write_ha_state()

        success = await self.hass.async_add_executor_job(
            self._api.set_setpoint, self._device_id, self._parameter_name, value
        )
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
            
            # Ajouter des infos contextuelles
            if self._parameter_name == "comfTemp":
                attrs["description"] = "Température de consigne en mode Confort"
            elif self._parameter_name == "ecoTemp":
                attrs["description"] = "Température de consigne en mode Économie d'énergie"
            elif self._parameter_name == "antifTemp":
                attrs["description"] = "Température de consigne en mode Hors-gel (OFF)"
                
            return attrs
        return {}
