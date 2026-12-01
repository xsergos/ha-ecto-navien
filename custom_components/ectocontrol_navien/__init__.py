from __future__ import annotations

import logging

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EctocontrolClient, EctocontrolError, object_class, object_group
from .const import (
    CLASS_BOILER,
    CONF_OBJECT_ID,
    CONF_SYSTEM_ID,
    CONF_TOKEN,
    DOMAIN,
    GROUP_DEVICE,
    MANUFACTURER,
    PLATFORMS,
)
from .coordinator import EctocontrolConfigEntry, EctocontrolCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: EctocontrolConfigEntry) -> bool:
    def _store_token(token: str) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_TOKEN: token}
        )

    client = EctocontrolClient(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        token=entry.data.get(CONF_TOKEN),
        token_callback=_store_token,
    )
    coordinator = EctocontrolCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    if (system := coordinator.system) is not None:
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, str(system.id))},
            name=system.name,
            manufacturer=MANUFACTURER,
            serial_number=system.serial_number,
        )
        coordinator.system_device_id = device.id

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: EctocontrolConfigEntry
) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(
    hass: HomeAssistant, entry: EctocontrolConfigEntry
) -> bool:
    if entry.version > 2:
        return False
    if entry.version == 2:
        return True

    client = EctocontrolClient(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        await client.async_login()
        systems = await client.async_get_systems()
        if len(systems) != 1:
            _LOGGER.error(
                "Ectocontrol: у аккаунта %s систем, автоматический перенос "
                "невозможен. Удалите интеграцию и добавьте её заново",
                len(systems),
            )
            return False
        system_id = int(systems[0]["id"])
        objects = await client.async_get_system_objects(system_id)
    except EctocontrolError as err:
        _LOGGER.error(
            "Ectocontrol: не удалось перенести настройки на API v4: %s. "
            "Перезагрузите интеграцию, когда кабинет будет доступен",
            err,
        )
        return False

    boiler_ids = [
        object_id
        for object_id, obj in objects.items()
        if isinstance(obj.get("type"), int)
        and object_group(obj["type"]) == GROUP_DEVICE
        and object_class(obj["type"]) == CLASS_BOILER
    ]
    if not boiler_ids:
        _LOGGER.error("Ectocontrol: в системе %s нет адаптера котла", system_id)
        return False
    boiler_id = boiler_ids[0]

    old_object_id = str(entry.data.get(CONF_OBJECT_ID) or entry.unique_id or "")
    if old_object_id:
        entity_registry = er.async_get(hass)
        prefix = f"{old_object_id}_"
        for entity in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        ):
            if entity.unique_id.startswith(prefix):
                entity_registry.async_update_entity(
                    entity.entity_id,
                    new_unique_id=f"{boiler_id}_{entity.unique_id.removeprefix(prefix)}",
                )

        device_registry = dr.async_get(hass)
        if device := device_registry.async_get_device_by_identifier(
            (DOMAIN, old_object_id), entry.entry_id
        ):
            device_registry.async_update_device(
                device.id, new_identifiers={(DOMAIN, str(system_id))}
            )

    hass.config_entries.async_update_entry(
        entry,
        data={
            CONF_USERNAME: entry.data[CONF_USERNAME],
            CONF_PASSWORD: entry.data[CONF_PASSWORD],
            CONF_SYSTEM_ID: system_id,
            CONF_TOKEN: client.token,
        },
        unique_id=str(system_id),
        version=2,
    )
    _LOGGER.info("Ectocontrol: настройки перенесены на API v4, система %s", system_id)
    return True
