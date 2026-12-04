"""Runtime data of a loaded GoodHome entry (entry.runtime_data)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .goodhome_api import GoodHomeAPI


@dataclass
class GoodHomeData:
    """What the platforms, services and options flow need from a loaded entry."""

    coordinator: DataUpdateCoordinator
    api: GoodHomeAPI
    # Options au chargement : un changement d'options recharge l'entrée
    options: dict[str, Any] = field(default_factory=dict)


type GoodHomeConfigEntry = ConfigEntry[GoodHomeData]


_SESSION_KEY = "goodhome_session"


@callback
def async_get_goodhome_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """One session for every GoodHome call, without cookies.

    The cloud authenticates with the token header and never needed cookies
    (the original client sent none). A cookie-less session can't mix two
    accounts, and Home Assistant closes it at shutdown.
    """
    if (session := hass.data.get(_SESSION_KEY)) is None:
        session = hass.data[_SESSION_KEY] = async_create_clientsession(
            hass, cookie_jar=aiohttp.DummyCookieJar()
        )
    return session
