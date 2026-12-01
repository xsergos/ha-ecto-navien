from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ERROR_TOO_MANY_ATTEMPTS,
    EctocontrolApiError,
    EctocontrolAuthError,
    EctocontrolClient,
    EctocontrolError,
)
from .const import CONF_SYSTEM_ID, CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)


class EctocontrolConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2

    def __init__(self) -> None:
        self._credentials: dict[str, Any] = {}
        self._token: str | None = None
        self._systems: dict[str, str] = {}

    async def _async_login(
        self, user_input: dict[str, Any]
    ) -> tuple[EctocontrolClient | None, dict[str, str]]:
        client = EctocontrolClient(
            async_get_clientsession(self.hass),
            user_input[CONF_USERNAME],
            user_input[CONF_PASSWORD],
        )
        try:
            await client.async_login()
        except EctocontrolAuthError:
            return None, {"base": "invalid_auth"}
        except EctocontrolApiError as err:
            if err.code == ERROR_TOO_MANY_ATTEMPTS:
                return None, {"base": "too_many_attempts"}
            _LOGGER.warning("Ectocontrol отклонил вход: %s", err)
            return None, {"base": "cannot_connect"}
        except EctocontrolError as err:
            _LOGGER.warning("Не удалось связаться с Ectocontrol: %s", err)
            return None, {"base": "cannot_connect"}
        return client, {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client, errors = await self._async_login(user_input)
            if client is not None:
                try:
                    systems = await client.async_get_systems()
                except EctocontrolError as err:
                    _LOGGER.warning("Не удалось получить список систем: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    if not systems:
                        return self.async_abort(reason="no_systems")
                    self._credentials = user_input
                    self._token = client.token
                    self._systems = {
                        str(system["id"]): _system_title(system) for system in systems
                    }
                    if len(self._systems) == 1:
                        return await self._async_create(next(iter(self._systems)))
                    return await self.async_step_system()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(AUTH_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_system(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_create(user_input[CONF_SYSTEM_ID])

        return self.async_show_form(
            step_id="system",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SYSTEM_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=system_id, label=title)
                                for system_id, title in self._systems.items()
                            ]
                        )
                    )
                }
            ),
        )

    async def _async_create(self, system_id: str) -> ConfigFlowResult:
        await self.async_set_unique_id(system_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=self._systems[system_id],
            data={
                CONF_USERNAME: self._credentials[CONF_USERNAME],
                CONF_PASSWORD: self._credentials[CONF_PASSWORD],
                CONF_SYSTEM_ID: int(system_id),
                CONF_TOKEN: self._token,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            client, errors = await self._async_login(user_input)
            if client is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_TOKEN: client.token,
                    },
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                AUTH_SCHEMA, {CONF_USERNAME: entry.data.get(CONF_USERNAME)}
            ),
            errors=errors,
        )


def _system_title(system: dict[str, Any]) -> str:
    name = system.get("name") or "Ectocontrol"
    serial = system.get("serial_number")
    return f"{name} ({serial})" if serial else str(name)
