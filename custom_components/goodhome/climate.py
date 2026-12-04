"""GoodHome Climate Platform."""
import logging
import asyncio

from homeassistant.components.climate import (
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
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEBOUNCE_DELAY, DOMAIN
from .entity import GoodHomeConfirmMixin, GoodHomeDeviceMixin, as_bool, async_add_devices

_LOGGER = logging.getLogger(__name__)

PRESET_MANUAL = "manual"
PRESET_MODES = [PRESET_COMFORT, PRESET_ECO, PRESET_MANUAL, PRESET_AWAY]

# Modes du planning (utilisés quand le cloud n'envoie pas noprog)
SCHEDULE_TARGET_MODES = (30, 60, 61)

# Comme ESPHome_GoodHome : noprog (mode manuel) décide entre HEAT et AUTO,
# targetMode 3 (hors-gel) vaut OFF, et targetMode 0 rend la main au planning.
HVAC_PARAMETERS = {
    HVACMode.OFF: {"noprog": True, "targetMode": 3},  # Manuel hors-gel
    HVACMode.HEAT: {"noprog": True, "targetMode": 1},  # Manuel confort
    HVACMode.AUTO: {"noprog": False, "targetMode": 0},  # Retour au planning
}

def _entities(coordinator, api, device):
    return [GoodHomeClimate(coordinator, api, device)]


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


class GoodHomeClimate(GoodHomeDeviceMixin, GoodHomeConfirmMixin, CoordinatorEntity, ClimateEntity):
    """Representation of a GoodHome Climate device."""

    _attr_translation_key = "thermostat"
    # Gardés dans l'état (templates) mais pas dans l'historique : la base
    # enregistrait ces valeurs, déjà présentes ailleurs, à chaque actualisation.
    _unrecorded_attributes = frozenset({
        "humidity", "window_open", "occupancy", "duty_cycle", "eco_temperature",
        "comfort_temperature", "antifreeze_temperature", "override_temperature",
        "override_time", "self_learning", "self_learning_improve", "self_learning_days",
        "firmware_version", "hardware_version", "code_name", "room_name",
        "window_timeout", "fault_system", "temperature_range", "temperature_color",
    })
    
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
    )
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = PRESET_MODES
    _attr_min_temp = 7
    _attr_max_temp = 30
    _attr_target_temperature_step = 0.5
    
    def __init__(self, coordinator, api, device):
        """Initialize the climate device."""
        super().__init__(coordinator)
        self._api = api
        self._device_id = device["id"]
        self._attr_name = device["name"]
        self._attr_unique_id = f"goodhome_climate_{device['id']}"
        self._debounce_task = None
        self._pending_temperature = None
        self._pending_hvac_mode = None
        self._pending_preset_mode = None
        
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
    
    def _get_device(self):
        """Get device from coordinator data."""
        for device in self.coordinator.data:
            if device["id"] == self._device_id:
                return device
        return None
    
    @property
    def current_temperature(self):
        """Return the current temperature."""
        device = self._get_device()
        if device and device.get("state"):
            return device["state"].get("currentTemp")
        return None
    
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
    def target_temperature(self):
        """Return the temperature we try to reach."""
        # Si une température est en attente, l'afficher immédiatement
        if self._pending_temperature is not None:
            return self._pending_temperature
        
        device = self._get_device()
        if device and device.get("state"):
            return device["state"].get("targetTemp")
        return None
    
    @property
    def hvac_mode(self):
        """Return hvac operation ie. heat, cool mode."""
        # Si un mode est en attente, l'afficher immédiatement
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
        if target_mode == 3:  # Hors-gel manuel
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
        # Si un preset est en attente, l'afficher immédiatement
        if self._pending_preset_mode is not None:
            return self._pending_preset_mode
        
        device = self._get_device()
        if device and device.get("state"):
            mode = device["state"].get("targetMode", 1)
            # Mapping inverse selon ESPHome_GoodHome
            if mode in [9, 60]:  # Forcé confort ou Auto confort
                return PRESET_COMFORT
            elif mode in [10, 30, 61]:  # Forcé éco, Éco auto (absence) ou Auto éco
                return PRESET_ECO
            elif mode in [1, 2, 3, 8, 70]:  # Modes manuels
                return PRESET_MANUAL
            elif mode in [5, 12]:  # Absence (longue ou courte)
                return PRESET_AWAY
        return PRESET_MANUAL
    
    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        device = self._get_device()
        if device and device.get("state"):
            state = device["state"]
            
            # Déterminer la plage de température pour couleur
            target_temp = state.get("targetTemp")
            if target_temp is None:
                temp_range = None
                temp_color = None
            elif target_temp <= 12.5:
                temp_range = "cold"  # Bleu
                temp_color = "#2196F3"
            elif target_temp <= 19.5:
                temp_range = "medium"  # Vert
                temp_color = "#4CAF50"
            else:
                temp_range = "hot"  # Rouge/Orange
                temp_color = "#FF5722"
            
            # Déterminer la raison du mode éco
            target_mode = state.get("targetMode", 0)
            eco_reason = None
            if target_mode == 2:
                eco_reason = "manual"  # Éco manuel
            elif target_mode == 30:
                eco_reason = "absence"  # Éco automatique après 20+ min sans présence
            elif target_mode == 61:
                eco_reason = "schedule"  # Éco selon planning auto
            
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
                "eco_reason": eco_reason,  # Raison du mode éco (manual/absence/schedule)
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
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return

        # Annuler la commande précédente (debounce ou confirmation en cours)
        if self._debounce_task is not None:
            self._debounce_task.cancel()
        self._async_cancel_confirmation()

        # Mettre à jour l'affichage immédiatement avec la valeur locale
        self._set_pending(temperature=temperature)
        self.async_write_ha_state()

        self._debounce_task = self.hass.async_create_background_task(
            self._debounced_set_temperature(temperature),
            name=f"goodhome set temperature {self.entity_id}",
        )

    async def _debounced_set_temperature(self, temperature):
        """Set temperature after debounce delay."""
        await asyncio.sleep(DEBOUNCE_DELAY)
        _LOGGER.debug("Setting temperature to %s after debounce", temperature)

        success = await self.hass.async_add_executor_job(
            self._api.set_temperature, self._device_id, temperature
        )
        if not success:
            # Le service a déjà rendu la main : on ne peut que journaliser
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
        success = await self.hass.async_add_executor_job(send)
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

    async def async_set_hvac_mode(self, hvac_mode: HVACMode):
        """Set new target hvac mode."""
        parameters = HVAC_PARAMETERS.get(hvac_mode)
        if parameters is None:
            raise HomeAssistantError(f"Unsupported HVAC mode: {hvac_mode}")

        # État optimiste : afficher immédiatement le nouveau mode
        self._cancel_pending_commands()
        self._set_pending(hvac_mode=hvac_mode)
        self.async_write_ha_state()

        await self._async_send(
            lambda: self._api.set_parameters(self._device_id, parameters),
            lambda: self._device_hvac_mode() == hvac_mode,
            f"HVAC mode {hvac_mode}",
        )

    async def async_set_preset_mode(self, preset_mode: str):
        """Set new preset mode."""
        # Mapping simplifié pour les presets courants
        # Pour un contrôle total, utiliser l'entité select.target_mode
        mode_map = {
            PRESET_COMFORT: 9,   # Forcé confort (retour auto)
            PRESET_ECO: 10,      # Forcé éco (retour auto)
            PRESET_MANUAL: 1,    # Manuel confort
            PRESET_AWAY: 5,      # Absence longue durée
        }
        mode = mode_map.get(preset_mode, 1)

        # État optimiste : afficher immédiatement le nouveau preset
        self._cancel_pending_commands()
        self._set_pending(preset_mode=preset_mode)
        self.async_write_ha_state()

        await self._async_send_mode(mode, f"preset {preset_mode}")

    async def async_will_remove_from_hass(self) -> None:
        if self._debounce_task is not None:
            self._debounce_task.cancel()
        await super().async_will_remove_from_hass()
