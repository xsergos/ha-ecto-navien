from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EctocontrolAuthError, EctocontrolClient, EctocontrolError
from .const import CONF_SYSTEM_ID, DOMAIN, UPDATE_INTERVAL
from .models import EctoObject

_LOGGER = logging.getLogger(__name__)

type EctocontrolConfigEntry = ConfigEntry[EctocontrolCoordinator]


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
        return {object_id: EctoObject.from_api(obj) for object_id, obj in raw.items()}

    async def async_set_settings(
        self, device_id: int, settings: dict[str, Any]
    ) -> None:
        try:
            await self.client.async_set_settings(device_id, settings)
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

        if self.data and device_id in self.data:
            data = dict(self.data)
            data[device_id] = data[device_id].with_settings(settings)
            self.async_set_updated_data(data)
