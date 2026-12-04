"""Tests for the diagnostics download."""
from __future__ import annotations

import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.goodhome.diagnostics import async_get_config_entry_diagnostics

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
