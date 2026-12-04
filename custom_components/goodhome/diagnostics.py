"""Diagnostics (Paramètres → Appareils et services → GoodHome → Télécharger les diagnostics)."""
from __future__ import annotations

import time
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant


# Retirés du fichier : identifiants, jetons, et ce qui localise le logement.
# Le titre de l'entrée et son unique_id contiennent l'email.
TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    "token",
    "refresh_token",
    "user_id",
    "userId",
    "title",
    "unique_id",
    "mac",
    "macAddress",
    "ssid",
    "ip",
    "ipAddress",
    "serial",
    "serialNumber",
    "latitude",
    "longitude",
    "lat",
    "lon",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry, with secrets removed."""
    diagnostics: dict[str, Any] = {
        "entry": async_redact_data(
            {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            TO_REDACT,
        ),
    }

    if entry.state is not ConfigEntryState.LOADED:
        diagnostics["loaded"] = False
        return diagnostics

    coordinator = entry.runtime_data.coordinator
    api = entry.runtime_data.api

    last_exception = repr(coordinator.last_exception) if coordinator.last_exception else None
    if last_exception:
        # Les URL d'erreur contiennent l'identifiant du compte ; les jetons,
        # par sécurité, au cas où un message d'erreur les reprendrait.
        for secret in (api.user_id, api.token, api.refresh_token):
            if secret:
                last_exception = last_exception.replace(str(secret), "**REDACTED**")
    diagnostics.update(
        {
            "loaded": True,
            "coordinator": {
                "last_update_success": coordinator.last_update_success,
                "update_interval_seconds": coordinator.update_interval.total_seconds()
                if coordinator.update_interval
                else None,
                "last_exception": last_exception,
            },
            # État de la session, sans le contenu des jetons
            "api": {
                "has_token": bool(api.token),
                "has_refresh_token": bool(api.refresh_token),
                "token_expires_in_seconds": round(api.token_expiry - time.time())
                if api.token_expiry
                else None,
                "has_socket_session": bool(api.sid),
            },
            "devices": async_redact_data(coordinator.data or [], TO_REDACT),
        }
    )
    return diagnostics
