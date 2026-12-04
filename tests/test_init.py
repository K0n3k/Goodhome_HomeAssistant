"""Tests for setting the integration up, reloading and unloading it."""
from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.goodhome.goodhome_api import (
    GoodHomeAuthError,
    GoodHomeConnectionError,
)

from .conftest import DOMAIN, FakeGoodHomeAPI, setup_entry


def reauth_flows(hass: HomeAssistant) -> list:
    return [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["handler"] == DOMAIN and flow["context"]["source"] == SOURCE_REAUTH
    ]


async def test_setup_creates_entities(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    for platform, unique_id in [
        ("climate", "goodhome_climate_d1"),
        ("climate", "goodhome_climate_d2"),
        ("sensor", "goodhome_d1_power_consumption"),
        ("binary_sensor", "goodhome_d1_connectivity"),
        ("switch", "goodhome_d1_window"),
        ("select", "goodhome_target_mode_d1"),
        ("number", "goodhome_d1_ecoTemp"),
    ]:
        assert registry.async_get_entity_id(platform, DOMAIN, unique_id), unique_id


async def test_unload(hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry) -> None:
    await setup_entry(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    assert config_entry.entry_id not in hass.data[DOMAIN]


async def test_rejected_password_at_setup_asks_for_a_new_one(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    mock_api.login.side_effect = GoodHomeAuthError("rejected")
    await setup_entry(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert len(reauth_flows(hass)) == 1


async def test_unreachable_cloud_at_setup_retries(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    mock_api.login.side_effect = GoodHomeConnectionError("down")
    await setup_entry(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not reauth_flows(hass)


async def test_failed_first_poll_retries(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    """A failed first poll used to create no entities at all; now setup retries."""
    mock_api.get_devices.side_effect = GoodHomeConnectionError("down")
    await setup_entry(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_rejected_password_while_polling_asks_for_a_new_one(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    mock_api.get_devices.side_effect = GoodHomeAuthError("rejected")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert len(reauth_flows(hass)) == 1


async def test_poll_failure_marks_entities_unavailable(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    entity_id = er.async_get(hass).async_get_entity_id("climate", DOMAIN, "goodhome_climate_d1")
    assert hass.states.get(entity_id).state != "unavailable"

    mock_api.get_devices.side_effect = GoodHomeConnectionError("down")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == "unavailable"
    assert not reauth_flows(hass)
