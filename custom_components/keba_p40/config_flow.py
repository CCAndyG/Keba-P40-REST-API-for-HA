"""Config- und Options-Flow für die KEBA P40 Integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import KebaApiError, KebaAuthError, KebaConnectionError, KebaP40ApiClient
from .const import (
    CONF_DEFAULT_RFID,
    CONF_MAX_CURRENT_LIMIT,
    CONF_PORT,
    CONF_REQUEST_TIMEOUT,
    CONF_RFID_NAMES,
    CONF_SCAN_INTERVAL_ACTIVE,
    CONF_SCAN_INTERVAL_IDLE,
    DEFAULT_MAX_CURRENT_LIMIT,
    DEFAULT_PORT,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_SCAN_INTERVAL_ACTIVE,
    DEFAULT_SCAN_INTERVAL_IDLE,
    DOMAIN,
    MAX_CURRENT_LIMIT_22KW,
)

_LOGGER = logging.getLogger(__name__)


async def _async_validate_connection(
    hass: Any,
    data: dict[str, Any],
) -> str | None:
    """Validiert Login und liefert falls vorhanden die Wallbox-Seriennummer."""
    session = async_get_clientsession(hass, verify_ssl=False)
    client = KebaP40ApiClient(
        session=session,
        host=data[CONF_HOST],
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        port=int(data.get(CONF_PORT, DEFAULT_PORT)),
        request_timeout=float(data.get(CONF_REQUEST_TIMEOUT, DEFAULT_REQUEST_TIMEOUT)),
    )
    await client.async_ensure_token(force_refresh=True)
    wallboxes = await client.async_fetch_wallboxes()
    if wallboxes and wallboxes[0].get("serialNumber"):
        return str(wallboxes[0]["serialNumber"])
    return None


class KebaP40ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Konfigurationsfluss für neue KEBA P40 Wallboxen."""

    VERSION = 1

    def __init__(self) -> None:
        self._reauth_entry: config_entries.ConfigEntry | None = None

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> KebaP40OptionsFlowHandler:
        return KebaP40OptionsFlowHandler()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            normalized = {**user_input, CONF_HOST: host}
            try:
                serial = await _async_validate_connection(self.hass, normalized)
            except KebaAuthError:
                errors["base"] = "invalid_auth"
            except KebaConnectionError:
                errors["base"] = "cannot_connect"
            except KebaApiError as err:
                _LOGGER.warning("Unerwarteter API-Fehler im Setup: %s", err)
                errors["base"] = "unknown"
            else:
                unique_id = serial or host.lower()
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                title = f"KEBA P40 ({serial})" if serial else host
                return self.async_create_entry(title=title, data=normalized)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Required(CONF_USERNAME, default="admin"): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
                        int, vol.Range(min=1, max=65535)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self,
        entry_data: dict[str, Any],
    ) -> FlowResult:
        """Startet Re-Authentifizierung bei abgelaufenem/geändertem Passwort."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        errors: dict[str, str] = {}
        assert self._reauth_entry is not None

        if user_input is not None:
            updated = {**self._reauth_entry.data, **user_input}
            try:
                await _async_validate_connection(self.hass, updated)
            except KebaAuthError:
                errors["base"] = "invalid_auth"
            except KebaConnectionError:
                errors["base"] = "cannot_connect"
            except KebaApiError:
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry, data=updated
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=self._reauth_entry.data.get(CONF_USERNAME, "admin"),
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )


class KebaP40OptionsFlowHandler(config_entries.OptionsFlow):
    """Ermöglicht Laufzeit-Anpassung von Polling-Intervallen, Timeout und Stromlimit."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self.config_entry.options
        data = self.config_entry.data

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL_ACTIVE,
                        default=options.get(
                            CONF_SCAN_INTERVAL_ACTIVE, DEFAULT_SCAN_INTERVAL_ACTIVE
                        ),
                    ): vol.All(int, vol.Range(min=2, max=30)),
                    vol.Optional(
                        CONF_SCAN_INTERVAL_IDLE,
                        default=options.get(
                            CONF_SCAN_INTERVAL_IDLE, DEFAULT_SCAN_INTERVAL_IDLE
                        ),
                    ): vol.All(int, vol.Range(min=5, max=120)),
                    vol.Optional(
                        CONF_REQUEST_TIMEOUT,
                        default=options.get(
                            CONF_REQUEST_TIMEOUT, DEFAULT_REQUEST_TIMEOUT
                        ),
                    ): vol.All(int, vol.Range(min=3, max=20)),
                    vol.Optional(
                        CONF_MAX_CURRENT_LIMIT,
                        default=options.get(
                            CONF_MAX_CURRENT_LIMIT, DEFAULT_MAX_CURRENT_LIMIT
                        ),
                    ): vol.In({16000: "16 A (11 kW)", MAX_CURRENT_LIMIT_22KW: "32 A (22 kW)"}),
                    vol.Optional(
                        CONF_PORT,
                        default=options.get(
                            CONF_PORT, data.get(CONF_PORT, DEFAULT_PORT)
                        ),
                    ): vol.All(int, vol.Range(min=1, max=65535)),
                    vol.Optional(
                        CONF_DEFAULT_RFID,
                        default=options.get(CONF_DEFAULT_RFID, ""),
                    ): str,
                    vol.Optional(
                        CONF_RFID_NAMES,
                        default=options.get(CONF_RFID_NAMES, ""),
                    ): str,
                }
            ),
        )
