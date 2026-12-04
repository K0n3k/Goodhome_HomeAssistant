"""Config flow pour GoodHome integration."""
import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD

from .goodhome_api import GoodHomeAPI, GoodHomeAuthError, GoodHomeConnectionError

_LOGGER = logging.getLogger(__name__)

DOMAIN = "goodhome"

class GoodHomeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for GoodHome."""

    VERSION = 1

    _reauth_entry: config_entries.ConfigEntry | None = None

    async def _async_validate_login(self, email: str, password: str) -> str | None:
        """Try to log in. Return an error key for the form, or None on success."""
        api = GoodHomeAPI(None, None, email, password)
        try:
            await self.hass.async_add_executor_job(api.login)
        except GoodHomeAuthError:
            return "invalid_auth"
        except GoodHomeConnectionError:
            return "cannot_connect"
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected error during GoodHome login")
            return "unknown"
        return None

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]

            await self.async_set_unique_id(email)
            self._abort_if_unique_id_configured()

            # Tester la connexion
            if error := await self._async_validate_login(email, password):
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title=f"GoodHome ({email})",
                    data={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                    },
                )

        # Afficher le formulaire
        data_schema = vol.Schema({
            vol.Required(CONF_EMAIL): str,
            vol.Required(CONF_PASSWORD): str,
        })

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        """Start re-login when GoodHome rejects the stored credentials."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Ask for the new password and update the existing entry."""
        errors = {}
        entry = self._reauth_entry
        email = entry.data.get(CONF_EMAIL, "")

        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            if error := await self._async_validate_login(email, password):
                errors["base"] = error
            else:
                # Même entrée : les entités et leurs réglages sont conservés
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_PASSWORD: password}
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"email": email},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Get the options flow for this handler."""
        # Ne pas passer config_entry : HA le fournit via self.config_entry,
        # et l'assigner soi-même est refusé depuis HA 2025.12.
        return GoodHomeOptionsFlow()


class GoodHomeOptionsFlow(config_entries.OptionsFlow):
    """Handle options for GoodHome."""

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                # Ici tu peux ajouter des options configurables
                # Par exemple: intervalle de mise à jour, etc.
            }),
        )
