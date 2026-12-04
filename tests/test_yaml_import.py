"""The YAML setup is retired: configuration.yaml is imported into a config entry."""
from __future__ import annotations

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.goodhome.goodhome_api import GoodHomeAuthError

from .conftest import DOMAIN, EMAIL, PASSWORD, FakeGoodHomeAPI


async def setup_yaml(hass: HomeAssistant, conf: dict) -> None:
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: conf})
    await hass.async_block_till_done(wait_background_tasks=True)


def issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def test_yaml_account_is_imported(hass: HomeAssistant, mock_api: FakeGoodHomeAPI) -> None:
    await setup_yaml(hass, {"email": EMAIL, "password": PASSWORD})

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data == {"email": EMAIL, "password": PASSWORD}
    assert entries[0].state is ConfigEntryState.LOADED
    assert er.async_get(hass).async_get_entity_id("climate", DOMAIN, "goodhome_climate_d1")

    assert issue(hass, "deprecated_yaml").severity is ir.IssueSeverity.WARNING


async def test_yaml_already_imported_is_not_duplicated(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI, config_entry
) -> None:
    config_entry.add_to_hass(hass)
    await setup_yaml(hass, {"email": EMAIL.upper(), "password": PASSWORD})

    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert issue(hass, "deprecated_yaml")


async def test_yaml_with_rejected_password(hass: HomeAssistant, mock_api: FakeGoodHomeAPI) -> None:
    mock_api.login.side_effect = GoodHomeAuthError("rejected")
    await setup_yaml(hass, {"email": EMAIL, "password": "wrong"})

    assert not hass.config_entries.async_entries(DOMAIN)
    found = issue(hass, "deprecated_yaml_import_failed")
    assert found.translation_placeholders == {"reason": "invalid_auth"}
    assert not issue(hass, "deprecated_yaml")


async def test_yaml_with_token_only_cannot_be_imported(
    hass: HomeAssistant, mock_api: FakeGoodHomeAPI
) -> None:
    await setup_yaml(hass, {"user_id": "user-1", "token": "token-secret"})

    assert not hass.config_entries.async_entries(DOMAIN)
    assert issue(hass, "deprecated_yaml_token")
    mock_api.login.assert_not_called()


@pytest.mark.parametrize("platform", ["climate", "sensor", "binary_sensor", "switch", "select", "number"])
def test_platforms_no_longer_have_a_yaml_setup(platform) -> None:
    import importlib

    module = importlib.import_module(f"custom_components.goodhome.{platform}")
    assert not hasattr(module, "async_setup_platform")
