"""Shared fixtures: a fake GoodHome cloud and a configured entry."""
from __future__ import annotations

import copy
from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

# Importé ici pour que patch() trouve le module même quand un seul fichier de test tourne
import custom_components.goodhome  # noqa: F401
import custom_components.goodhome.config_flow  # noqa: F401

DOMAIN = "goodhome"
EMAIL = "me@example.com"
PASSWORD = "s3cret-pass"

DEVICES = [
    {
        "id": "d1",
        "name": "Salon",
        "type": "radiator",
        "connected": True,
        "state": {
            "currentTemp": 19.5,
            "targetTemp": 20.0,
            "targetMode": 9,
            "humidity": 45,
            "dutyCycle": 50,
            "codeName": "DLRIRFH1800",
            "comfTemp": 20.0,
            "ecoTemp": 17.0,
            "antifTemp": 7.0,
            "window": False,
            "fwVer": "1.2.3",
            "mac": "AA:BB:CC:DD:EE:FF",
            "ssid": "HomeWifi",
        },
    },
    {
        "id": "d2",
        "name": "Bureau",
        "type": "radiator",
        "connected": True,
        "state": {"currentTemp": 18.0, "targetTemp": 18.0, "targetMode": 61, "dutyCycle": 20, "codeName": "GHRAD"},
    },
]


class FakeGoodHomeAPI:
    """Stands in for GoodHomeAPI: same attributes, MagicMock methods."""

    def __init__(self) -> None:
        self.user_id = "user-1"
        self.token = "token-secret"
        self.refresh_token = "refresh-secret"
        self.token_expiry = None
        self.sid = "sid-1"
        self.devices = copy.deepcopy(DEVICES)
        self.login = AsyncMock(return_value=True)
        self.get_devices = AsyncMock(side_effect=lambda: copy.deepcopy(self.devices))
        for name in (
            "set_temperature", "set_mode", "set_parameter", "set_parameters", "set_setpoint", "identify_device"
        ):
            setattr(self, name, AsyncMock(return_value=True))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/goodhome."""
    yield


@pytest.fixture
def mock_api() -> Generator[FakeGoodHomeAPI]:
    """Replace the GoodHome client everywhere the integration builds one."""
    api = FakeGoodHomeAPI()
    with (
        patch("custom_components.goodhome.GoodHomeAPI", return_value=api),
        patch("custom_components.goodhome.config_flow.GoodHomeAPI", return_value=api),
    ):
        yield api


@pytest.fixture
def no_delays() -> Generator[None]:
    """Run debounce and confirmation polling without waiting."""
    with (
        patch("custom_components.goodhome.climate.DEBOUNCE_DELAY", 0),
        patch("custom_components.goodhome.entity.POLLING_INTERVAL", 0),
        patch("custom_components.goodhome.entity.POLLING_MAX_ATTEMPTS", 2),
    ):
        yield


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A GoodHome entry as the config flow creates it."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"GoodHome ({EMAIL})",
        unique_id=EMAIL,
        data={CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD},
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add the entry and set it up."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
