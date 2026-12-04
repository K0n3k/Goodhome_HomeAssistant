"""Tests for the diagnostics download."""
from __future__ import annotations

import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.goodhome.diagnostics import async_get_config_entry_diagnostics
from custom_components.goodhome.goodhome_api import GoodHomeConnectionError

from .conftest import EMAIL, PASSWORD, FakeGoodHomeAPI, setup_entry

SECRETS = [EMAIL, PASSWORD, "token-secret", "refresh-secret", "user-1", "AA:BB:CC:DD:EE:FF", "HomeWifi"]


async def test_diagnostics_contain_no_secrets(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)

    dump = json.dumps(diagnostics, default=str)
    for secret in SECRETS:
        assert secret not in dump, secret

    assert diagnostics["loaded"] is True
    assert diagnostics["api"]["has_token"] is True
    assert diagnostics["coordinator"]["last_update_success"] is True
    assert diagnostics["devices"][0]["state"]["fwVer"] == "1.2.3"  # useful data kept
    assert mock_api.devices[0]["state"]["mac"] == "AA:BB:CC:DD:EE:FF"  # live data untouched


async def test_diagnostics_when_not_loaded(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    config_entry.add_to_hass(hass)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["loaded"] is False
    assert EMAIL not in json.dumps(diagnostics, default=str)


async def test_diagnostics_hide_account_id_in_last_error(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    mock_api.get_devices.side_effect = GoodHomeConnectionError(
        "GET https://shkf02.goodhome.com/v1/users/user-1/devices failed (HTTP 500)"
    )
    await config_entry.runtime_data.coordinator.async_refresh()

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert "HTTP 500" in diagnostics["coordinator"]["last_exception"]
    assert "user-1" not in json.dumps(diagnostics, default=str)


async def test_diagnostics_hide_tokens_in_last_error(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry: MockConfigEntry
) -> None:
    await setup_entry(hass, config_entry)
    mock_api.get_devices.side_effect = GoodHomeConnectionError(
        "headers={'access-token': 'token-secret'} refresh=refresh-secret"
    )
    await config_entry.runtime_data.coordinator.async_refresh()

    dumped = json.dumps(await async_get_config_entry_diagnostics(hass, config_entry), default=str)
    assert "token-secret" not in dumped
    assert "refresh-secret" not in dumped
