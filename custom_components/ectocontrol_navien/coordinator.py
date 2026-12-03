from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EctocontrolAuthError, EctocontrolClient, EctocontrolError
from .const import COMMAND_TIMEOUT, CONF_SYSTEM_ID, DOMAIN, UPDATE_INTERVAL
from .models import EctoObject

_LOGGER = logging.getLogger(__name__)

type EctocontrolConfigEntry = ConfigEntry[EctocontrolCoordinator]


@dataclass(frozen=True, slots=True)
class PendingCommand:
    command_id: str | None
    settings: dict[str, Any]
    expires: datetime


def _leaves(settings: dict[str, Any], prefix: tuple[str, ...] = ()) -> dict:
    result: dict[tuple[str, ...], Any] = {}
    for key, value in settings.items():
        if isinstance(value, dict):
            result.update(_leaves(value, (*prefix, key)))
        else:
            result[(*prefix, key)] = value
    return result


def _applied(current: dict[str, Any], wanted: dict[str, Any]) -> bool:
    actual = _leaves(current)
    return all(actual.get(path) == value for path, value in _leaves(wanted).items())


class EctocontrolCoordinator(DataUpdateCoordinator[dict[int, EctoObject]]):
    config_entry: EctocontrolConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EctocontrolConfigEntry,
        client: EctocontrolClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.system_id: int = int(entry.data[CONF_SYSTEM_ID])
        self.system_device_id: str | None = None
        self._pending: dict[int, list[PendingCommand]] = {}

    @property
    def system(self) -> EctoObject | None:
        return self.data.get(self.system_id) if self.data else None

    async def _async_update_data(self) -> dict[int, EctoObject]:
        try:
            raw = await self.client.async_get_system_objects(self.system_id)
        except EctocontrolAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except EctocontrolError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        objects = {
            object_id: EctoObject.from_api(obj) for object_id, obj in raw.items()
        }
        return self._overlay_pending(objects)

    def _overlay_pending(self, objects: dict[int, EctoObject]) -> dict[int, EctoObject]:
        now = dt_util.utcnow()
        for device_id, commands in list(self._pending.items()):
            obj = objects.get(device_id)
            kept: list[PendingCommand] = []
            for command in commands:
                if obj is not None and _applied(obj.settings, command.settings):
                    _LOGGER.debug(
                        "Команда %s применена: %s", command.command_id, command.settings
                    )
                elif now >= command.expires:
                    _LOGGER.warning(
                        "Команда %s не применена за %s с: %s",
                        command.command_id,
                        COMMAND_TIMEOUT,
                        command.settings,
                    )
                else:
                    kept.append(command)
            if obj is not None:
                for command in kept:
                    obj = obj.with_settings(command.settings)
                objects[device_id] = obj
            if kept:
                self._pending[device_id] = kept
            else:
                self._pending.pop(device_id, None)
        return objects

    async def async_set_settings(
        self, device_id: int, settings: dict[str, Any]
    ) -> None:
        try:
            command_id = await self.client.async_set_settings(device_id, settings)
        except EctocontrolAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except EctocontrolError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        paths = set(_leaves(settings))
        pending = [
            command
            for command in self._pending.get(device_id, [])
            if not set(_leaves(command.settings)) <= paths
        ]
        pending.append(
            PendingCommand(
                command_id,
                settings,
                dt_util.utcnow() + timedelta(seconds=COMMAND_TIMEOUT),
            )
        )
        self._pending[device_id] = pending

        if self.data and device_id in self.data:
            data = dict(self.data)
            data[device_id] = data[device_id].with_settings(settings)
            self.async_set_updated_data(data)
