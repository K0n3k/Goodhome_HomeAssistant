"""Tests for the entities, driven through Home Assistant service calls."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.climate import HVACMode
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.goodhome.climate import GoodHomeClimate
from custom_components.goodhome.select import TARGET_MODE_OPTIONS, TARGET_MODES

from .conftest import DOMAIN, FakeGoodHomeAPI, setup_entry

COMPONENT = Path(__file__).parent.parent / "custom_components" / "goodhome"


def entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found, unique_id
    return found


async def call(hass: HomeAssistant, domain: str, service: str, target: str, **data) -> None:
    await hass.services.async_call(domain, service, {ATTR_ENTITY_ID: target, **data}, blocking=True)


@pytest.fixture
async def loaded(hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry, no_delays):
    await setup_entry(hass, config_entry)
    return mock_api


# ---------------------------------------------------------------- climate


async def test_climate_set_temperature(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "set_temperature", climate, temperature=21.5)
    # Shown at once, sent after the debounce
    assert hass.states.get(climate).attributes["temperature"] == 21.5

    await hass.async_block_till_done(wait_background_tasks=True)
    loaded.set_temperature.assert_called_once_with("d1", 21.5)


async def test_climate_hvac_and_presets(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")

    await call(hass, "climate", "set_hvac_mode", climate, hvac_mode=HVACMode.OFF)
    loaded.set_parameters.assert_called_with("d1", {"noprog": True, "targetMode": 3})
    assert hass.states.get(climate).state == HVACMode.OFF

    await call(hass, "climate", "set_preset_mode", climate, preset_mode="eco")
    loaded.set_mode.assert_called_with("d1", 10)
    assert hass.states.get(climate).attributes["preset_mode"] == "eco"
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_climate_set_temperature_with_hvac_mode(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    """climate.set_temperature may carry an hvac_mode: HA leaves it to us."""
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "set_temperature", climate, temperature=21, hvac_mode=HVACMode.AUTO)
    loaded.set_parameters.assert_called_once_with("d1", {"noprog": False, "targetMode": 0})
    state = hass.states.get(climate)
    assert (state.state, state.attributes["temperature"]) == (HVACMode.AUTO, 21)

    await hass.async_block_till_done(wait_background_tasks=True)
    loaded.set_temperature.assert_called_once_with("d1", 21)


async def test_climate_set_temperature_with_off_only_turns_off(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "set_temperature", climate, temperature=21, hvac_mode=HVACMode.OFF)
    loaded.set_parameters.assert_called_once_with("d1", {"noprog": True, "targetMode": 3})
    await hass.async_block_till_done(wait_background_tasks=True)
    loaded.set_temperature.assert_not_called()


async def test_climate_turn_on_and_off(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    """Off is frost protection; on hands control back to the schedule."""
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "turn_off", climate)
    loaded.set_parameters.assert_called_with("d1", {"noprog": True, "targetMode": 3})
    await call(hass, "climate", "turn_on", climate)
    loaded.set_parameters.assert_called_with("d1", {"noprog": False, "targetMode": 0})
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_climate_failed_command_raises(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    loaded.set_parameters.return_value = False
    with pytest.raises(HomeAssistantError):
        await call(hass, "climate", "set_hvac_mode", climate, hvac_mode=HVACMode.OFF)
    assert hass.states.get(climate).state == HVACMode.HEAT  # optimistic state dropped


@pytest.mark.parametrize(
    ("old", "native"),
    [
        ("_attr_temperature_unit", "_attr_native_temperature_unit"),
        ("current_temperature", "native_current_temperature"),
        ("target_temperature", "native_target_temperature"),
    ],
)
def test_climate_provides_native_and_old_temperature_members(old, native) -> None:
    """HA 2026.11+ warns about a class that provides only the old name (gone in
    2027.11); older HA only reads the old name. The class itself must define both:
    HA keeps quiet when the class providing the member also provides the native name."""
    members = vars(GoodHomeClimate)
    assert old in members and native in members
    if not old.startswith("_attr_"):
        # The same property under both names (HA wraps _attr_ members itself)
        assert members[old] is members[native]


async def test_climate_temperatures_in_celsius(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    state = hass.states.get(climate)
    assert state.attributes["current_temperature"] == 19.5
    assert state.attributes["temperature"] == 20.0
    assert hass.config.units.temperature_unit == "°C"


async def test_climate_short_absence_for_a_duration(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    from datetime import datetime, timedelta, timezone

    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    before = datetime.now(timezone.utc)

    def apply(device_id, parameters):
        loaded.devices[0]["state"].update(parameters)
        return True

    loaded.set_parameters.side_effect = apply
    await call(hass, DOMAIN, "set_short_absence", climate, duration={"hours": 8})

    loaded.set_parameters.assert_called_once()
    device_id, parameters = loaded.set_parameters.call_args.args
    assert device_id == "d1"
    assert parameters["targetMode"] == 12
    until = parameters["overrideTime"]
    assert until.endswith(".000Z")  # same format as the cloud
    end = datetime.strptime(until, "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=timezone.utc)
    assert timedelta(hours=8) - timedelta(seconds=1) <= end - before <= timedelta(hours=8, minutes=1)
    assert hass.states.get(climate).attributes["preset_mode"] == "away"

    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(climate)
    assert state.attributes["preset_mode"] == "away"  # confirmed by the cloud
    assert state.attributes["override_time"] == until


@pytest.mark.parametrize("duration", [{"seconds": 30}, {"days": 8}, {"hours": 0}])
async def test_climate_short_absence_rejects_out_of_range(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI, duration
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    with pytest.raises(Exception):
        await call(hass, DOMAIN, "set_short_absence", climate, duration=duration)
    loaded.set_parameters.assert_not_called()


async def test_climate_short_absence_refused_by_cloud(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    loaded.set_parameters.return_value = False
    with pytest.raises(HomeAssistantError):
        await call(hass, DOMAIN, "set_short_absence", climate, duration="08:00:00")
    assert hass.states.get(climate).attributes["preset_mode"] == "comfort"  # targetMode 9


async def test_climate_eco_after_absence_is_eco_preset(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    loaded.devices[0]["state"]["targetMode"] = 30
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    state = hass.states.get(climate)
    assert state.attributes["preset_mode"] == "eco"
    assert state.attributes["eco_reason"] == "absence"


async def test_climate_schedule_frost_is_auto_eco(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    """targetMode 4: the schedule's energy-saving period at the frost temperature."""
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    loaded.devices[0]["state"].update(targetMode=4, targetTemp=7, noprog=False)
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    state = hass.states.get(climate)
    assert state.state == HVACMode.AUTO
    assert state.attributes["preset_mode"] == "eco"
    assert state.attributes["eco_reason"] == "schedule"


async def refresh(hass: HomeAssistant) -> None:
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()


async def test_climate_auto_returns_to_the_schedule(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    assert HVACMode.AUTO in hass.states.get(climate).attributes["hvac_modes"]

    def apply(device_id, parameters):
        loaded.devices[0]["state"].update(parameters)
        loaded.devices[0]["state"]["targetMode"] = 61  # the radiator goes back to its schedule
        return True

    loaded.set_parameters.side_effect = apply
    await call(hass, "climate", "set_hvac_mode", climate, hvac_mode=HVACMode.AUTO)
    loaded.set_parameters.assert_called_once_with("d1", {"noprog": False, "targetMode": 0})
    assert hass.states.get(climate).state == HVACMode.AUTO

    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(climate).state == HVACMode.AUTO  # confirmed by the cloud


@pytest.mark.parametrize(
    ("noprog", "target_mode", "expected"),
    [
        (False, 61, HVACMode.AUTO),  # schedule, eco period
        (False, 0, HVACMode.AUTO),  # just went back to the schedule
        ("0", 60, HVACMode.AUTO),
        (True, 1, HVACMode.HEAT),
        ("1", 9, HVACMode.HEAT),
        (False, 3, HVACMode.OFF),  # frost protection, whatever noprog says
        (None, 60, HVACMode.AUTO),  # without noprog: inferred from the mode
        (None, 4, HVACMode.AUTO),  # schedule, energy-saving period at frost temperature
        (None, 9, HVACMode.HEAT),
        (None, 0, HVACMode.HEAT),  # 0 is no longer taken for OFF
    ],
)
async def test_climate_hvac_mode_from_the_cloud(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI, noprog, target_mode, expected
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    state = loaded.devices[0]["state"]
    state["targetMode"] = target_mode
    if noprog is None:
        state.pop("noprog", None)
    else:
        state["noprog"] = noprog
    await refresh(hass)
    assert hass.states.get(climate).state == expected


@pytest.mark.parametrize(
    ("duty_cycle", "target_mode", "expected"),
    [(50, 9, "heating"), (0, 9, "idle"), (0, 3, "off"), (30, 3, "heating"), (None, 9, None)],
)
async def test_climate_shows_heating_or_idle(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI, duty_cycle, target_mode, expected
) -> None:
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    loaded.devices[0]["state"].update(dutyCycle=duty_cycle, targetMode=target_mode)
    await refresh(hass)
    assert hass.states.get(climate).attributes.get("hvac_action") == expected


# ---------------------------------------------------------------- switch


async def test_switch_on_is_confirmed(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    switch = entity_id(hass, "switch", "goodhome_d1_window")

    def apply(device_id, name, value):
        loaded.devices[0]["state"][name] = value
        return True

    loaded.set_parameter.side_effect = apply
    await call(hass, "switch", "turn_on", switch)
    assert hass.states.get(switch).state == "on"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(switch).state == "on"  # confirmed by the cloud
    loaded.set_parameter.assert_called_once_with("d1", "window", True)


async def test_switch_failed_command_raises(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    switch = entity_id(hass, "switch", "goodhome_d1_window")
    loaded.set_parameter.return_value = False
    with pytest.raises(HomeAssistantError):
        await call(hass, "switch", "turn_on", switch)
    assert hass.states.get(switch).state == "off"


# ---------------------------------------------------------------- select


async def test_select_uses_stable_keys(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    select = entity_id(hass, "select", "goodhome_target_mode_d1")
    state = hass.states.get(select)
    assert state.state == "forced_comfort"  # targetMode 9
    assert state.attributes["options"] == TARGET_MODE_OPTIONS

    await call(hass, "select", "select_option", select, option="forced_eco")
    loaded.set_parameter.assert_called_with("d1", "targetMode", 10)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_select_rejects_old_french_labels(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    select = entity_id(hass, "select", "goodhome_target_mode_d1")
    with pytest.raises(Exception):
        await call(hass, "select", "select_option", select, option="Forcé Confort")
    loaded.set_parameter.assert_not_called()


@pytest.mark.parametrize(
    ("option", "value"),
    [("auto_frost", 4), ("eco_auto_absence", 30), ("auto_comfort", 60), ("auto_eco", 61)],
)
async def test_select_shows_radiator_modes_but_does_not_send_them(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI, option, value
) -> None:
    """Modes the radiator sets itself: shown, but GoodHome ignores them when sent."""
    select = entity_id(hass, "select", "goodhome_target_mode_d1")
    loaded.devices[0]["state"]["targetMode"] = value
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    assert hass.states.get(select).state == option

    loaded.devices[0]["state"]["targetMode"] = 9
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    with pytest.raises(HomeAssistantError):
        await call(hass, "select", "select_option", select, option=option)
    loaded.set_parameter.assert_not_called()
    assert hass.states.get(select).state == "forced_comfort"


async def test_select_unknown_mode_is_unknown(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    select = entity_id(hass, "select", "goodhome_target_mode_d1")
    loaded.devices[0]["state"]["targetMode"] = 99
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    assert hass.states.get(select).state == "unknown"


@pytest.mark.parametrize("path", ["strings.json", "translations/en.json", "translations/fr.json"])
def test_every_mode_is_translated(path) -> None:
    strings = json.loads((COMPONENT / path).read_text(encoding="utf-8"))
    translated = set(strings["entity"]["select"]["target_mode"]["state"])
    assert translated == set(TARGET_MODES) == set(TARGET_MODE_OPTIONS)


# ---------------------------------------------------------------- number


async def test_number_sets_setpoint(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    number = entity_id(hass, "number", "goodhome_d1_ecoTemp")
    await call(hass, "number", "set_value", number, value=18)
    assert float(hass.states.get(number).state) == 18.0
    loaded.set_setpoint.assert_called_once_with("d1", "ecoTemp", 18.0)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(("value", "sent"), [(19.3, 19.5), (19.2, 19.0), (19.75, 20.0)])
async def test_number_snaps_to_the_half_degree(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI, value, sent
) -> None:
    """HA checks min/max, not the step: an off-step value is never confirmed."""
    number = entity_id(hass, "number", "goodhome_d1_ecoTemp")

    def apply(device_id, parameter, temperature):
        loaded.devices[0]["state"][parameter] = round(float(temperature), 1)
        return True

    loaded.set_setpoint.side_effect = apply
    await call(hass, "number", "set_value", number, value=value)
    loaded.set_setpoint.assert_called_once_with("d1", "ecoTemp", sent)
    assert float(hass.states.get(number).state) == sent
    await hass.async_block_till_done(wait_background_tasks=True)
    assert float(hass.states.get(number).state) == sent


# ---------------------------------------------------------------- power sensor


async def test_power_from_model_and_override(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, options={"power_overrides": {"d2": 2000}})
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    salon = entity_id(hass, "sensor", "goodhome_d1_power_consumption")
    bureau = entity_id(hass, "sensor", "goodhome_d2_power_consumption")
    assert float(hass.states.get(salon).state) == 900.0  # 50 % of 1800 W read from DLRIRFH1800
    assert float(hass.states.get(bureau).state) == 400.0  # 20 % of the 2000 W override

    info = hass.states.get(entity_id(hass, "sensor", "goodhome_d2_device_info"))
    assert info.attributes["power_watts"] == 2000
    assert info.attributes["power_source"] == "options"


async def test_power_unknown_without_model_or_override(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    """GHRAD has no wattage in its name: unknown, not a false 0 W."""
    bureau = entity_id(hass, "sensor", "goodhome_d2_power_consumption")
    assert hass.states.get(bureau).state == "unknown"


async def test_problem_sensor_ignores_null_fault(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    problem = entity_id(hass, "binary_sensor", "goodhome_d1_problem")
    loaded.devices[0]["state"]["faultSystem"] = None
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    assert hass.states.get(problem).state == "off"
    loaded.devices[0]["state"]["faultSystem"] = 4
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.coordinator.async_refresh()
    assert hass.states.get(problem).state == "on"


# ---------------------------------------------------------------- recorder and device page

# The only attributes still recorded in history (not available elsewhere)
RECORDED = {"eco_reason", "target_mode_value", "fault_code"}


async def test_extra_attributes_stay_out_of_the_history(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    registry = er.async_get(hass)
    checked = 0
    for entry in registry.entities.values():
        if entry.platform != DOMAIN or entry.disabled:
            continue
        entity = hass.data[entry.domain].get_entity(entry.entity_id)
        extra = set(entity.extra_state_attributes or {})
        assert extra - entity._unrecorded_attributes <= RECORDED, entry.entity_id
        checked += 1
    assert checked > 20


async def test_entity_categories(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    registry = er.async_get(hass)

    def category(platform, unique_id):
        return registry.async_get(entity_id(hass, platform, unique_id)).entity_category

    assert category("switch", "goodhome_d1_window") == "config"
    assert category("number", "goodhome_d1_ecoTemp") == "config"
    assert category("binary_sensor", "goodhome_d1_problem") == "diagnostic"
    assert category("sensor", "goodhome_d1_self_learning_days") == "diagnostic"
    assert category("climate", "goodhome_climate_d1") is None
    assert category("select", "goodhome_target_mode_d1") is None


async def test_setpoint_sensors_duplicate_numbers_and_start_disabled(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    entry = er.async_get(hass).async_get(entity_id(hass, "sensor", "goodhome_d1_eco_temp"))
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION


@pytest.mark.parametrize("path", ["strings.json", "translations/en.json", "translations/fr.json"])
def test_every_preset_is_translated(path) -> None:
    from custom_components.goodhome.climate import PRESET_MODES

    strings = json.loads((COMPONENT / path).read_text(encoding="utf-8"))
    presets = strings["entity"]["climate"]["thermostat"]["state_attributes"]["preset_mode"]["state"]
    assert set(presets) == set(PRESET_MODES)


async def test_offline_radiator_makes_its_entities_unavailable(
    hass: HomeAssistant, loaded: FakeGoodHomeAPI
) -> None:
    """The select used to stay available when its radiator went offline."""
    loaded.devices[0]["connected"] = False
    await refresh(hass)
    registry = er.async_get(hass)
    for entry in registry.entities.values():
        if entry.platform != DOMAIN or entry.disabled or "_d1" not in entry.unique_id:
            continue
        state = hass.states.get(entry.entity_id).state
        if entry.unique_id == "goodhome_d1_connectivity":
            assert state == "off"  # stays available to show the disconnection
        else:
            assert state == "unavailable", entry.entity_id


# ---------------------------------------------------------------- mode entities agree


@pytest.fixture
async def slow_confirm(hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry):
    """Commands are never confirmed by the cloud, and checking takes forever."""
    from unittest.mock import patch

    with (
        patch("custom_components.goodhome.entity.POLLING_INTERVAL", 3600),
        patch("custom_components.goodhome.climate.DEBOUNCE_DELAY", 3600),
    ):
        await setup_entry(hass, config_entry)
        yield mock_api
        await hass.config_entries.async_unload(config_entry.entry_id)


@pytest.mark.parametrize(
    ("domain", "service", "unique_id", "data"),
    [
        ("select", "select_option", "goodhome_target_mode_d1", {"option": "manual_eco"}),
        ("switch", "turn_off", "goodhome_d1_noprog", {}),
    ],
    ids=["mode-select", "manual-switch"],
)
async def test_mode_command_elsewhere_clears_the_thermostat(
    hass: HomeAssistant, slow_confirm: FakeGoodHomeAPI, domain, service, unique_id, data
) -> None:
    """The thermostat kept showing its own pending preset for up to 40 s."""
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "set_preset_mode", climate, preset_mode="eco")
    assert hass.states.get(climate).attributes["preset_mode"] == "eco"  # pending

    await call(hass, domain, service, entity_id(hass, domain, unique_id), **data)
    assert hass.states.get(climate).attributes["preset_mode"] == "comfort"  # cloud: targetMode 9


async def test_thermostat_mode_clears_the_mode_select(
    hass: HomeAssistant, slow_confirm: FakeGoodHomeAPI
) -> None:
    select = entity_id(hass, "select", "goodhome_target_mode_d1")
    await call(hass, "select", "select_option", select, option="manual_eco")
    assert hass.states.get(select).state == "manual_eco"  # pending

    await call(hass, "climate", "set_hvac_mode", entity_id(hass, "climate", "goodhome_climate_d1"), hvac_mode=HVACMode.OFF)
    assert hass.states.get(select).state == "forced_comfort"  # cloud: targetMode 9


async def test_mode_picked_after_a_temperature_is_not_undone(
    hass: HomeAssistant, slow_confirm: FakeGoodHomeAPI
) -> None:
    """A temperature still in its debounce used to land later and undo the new mode."""
    climate = entity_id(hass, "climate", "goodhome_climate_d1")
    await call(hass, "climate", "set_temperature", climate, temperature=21)
    await call(hass, "select", "select_option", entity_id(hass, "select", "goodhome_target_mode_d1"), option="manual_eco")

    state = hass.states.get(climate)
    assert state.attributes["temperature"] == 20.0  # pending 21 dropped
    climate_entity = hass.data["climate"].get_entity(climate)
    assert climate_entity._debounce_task is None
    slow_confirm.set_temperature.assert_not_called()


# ---------------------------------------------------------------- cloud booleans


async def test_string_booleans_from_the_cloud(hass: HomeAssistant, loaded: FakeGoodHomeAPI) -> None:
    """The cloud may send "0"/"1": bool("0") is True."""
    loaded.devices[0]["state"]["selfLearningImprove"] = "0"
    loaded.devices[1]["connected"] = "0"
    await refresh(hass)

    assert hass.states.get(entity_id(hass, "binary_sensor", "goodhome_d1_self_learning_improve")).state == "off"
    assert hass.states.get(entity_id(hass, "climate", "goodhome_climate_d2")).state == "unavailable"
    assert hass.states.get(entity_id(hass, "binary_sensor", "goodhome_d2_connectivity")).state == "off"
