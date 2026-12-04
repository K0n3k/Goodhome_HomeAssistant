"""Runtime data of a loaded GoodHome entry (entry.runtime_data)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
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
