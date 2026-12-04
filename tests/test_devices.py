"""Tests for the device page and radiators added or removed in the GoodHome app."""
from __future__ import annotations

import copy

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.goodhome import async_remove_config_entry_device

from .conftest import DOMAIN, FakeGoodHomeAPI, setup_entry


def device(hass: HomeAssistant, device_id: str) -> dr.DeviceEntry | None:
    return dr.async_get(hass).async_get_device(identifiers={(DOMAIN, device_id)})


def entities_of(hass: HomeAssistant, device_id: str) -> list[er.RegistryEntry]:
    found = device(hass, device_id)
    return er.async_entries_for_device(er.async_get(hass), found.id) if found else []


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.data[DOMAIN][entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()


async def test_device_page_shows_model_and_versions(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    mock_api.devices[0]["state"]["HwVer"] = 2
    await setup_entry(hass, config_entry)

    salon = device(hass, "d1")
    assert (salon.manufacturer, salon.model, salon.sw_version, salon.hw_version) == (
        "GoodHome",
        "DLRIRFH1800",
        "1.2.3",
        "2",
    )
    bureau = device(hass, "d2")
    assert (bureau.model, bureau.sw_version) == ("GHRAD", None)


async def test_firmware_update_reaches_the_device_page(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    mock_api.devices[0]["state"]["fwVer"] = "1.3.0"
    await refresh(hass, config_entry)
    assert device(hass, "d1").sw_version == "1.3.0"


async def test_new_radiator_appears_without_reload(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    per_radiator = len(entities_of(hass, "d1"))
    assert device(hass, "d3") is None

    new = copy.deepcopy(mock_api.devices[1])
    new.update(id="d3", name="Chambre")
    mock_api.devices.append(new)
    await refresh(hass, config_entry)

    assert len(entities_of(hass, "d3")) == per_radiator
    climate = er.async_get(hass).async_get_entity_id("climate", DOMAIN, "goodhome_climate_d3")
    assert hass.states.get(climate).state != "unavailable"

    # Les radiateurs déjà connus ne sont pas ajoutés une seconde fois
    await refresh(hass, config_entry)
    assert len(entities_of(hass, "d1")) == per_radiator
    assert len(entities_of(hass, "d3")) == per_radiator


async def test_new_radiator_gets_its_power_override(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, options={"power_overrides": {"d3": 1000}})
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    new = copy.deepcopy(mock_api.devices[1])
    new.update(id="d3", name="Chambre")
    mock_api.devices.append(new)
    await refresh(hass, config_entry)

    power = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "goodhome_d3_power_consumption")
    assert float(hass.states.get(power).state) == 200.0  # 20 % of 1000 W


async def test_only_radiators_gone_from_the_account_can_be_deleted(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    del mock_api.devices[1]  # Bureau supprimé dans l'app GoodHome
    await refresh(hass, config_entry)

    assert not await async_remove_config_entry_device(hass, config_entry, device(hass, "d1"))
    assert await async_remove_config_entry_device(hass, config_entry, device(hass, "d2"))
