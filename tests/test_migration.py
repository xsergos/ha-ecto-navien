from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.ectocontrol_navien.const import DOMAIN

from .conftest import BOILER_ID, LOGIN_URL, SYSTEM_ID

OLD_OBJECT_ID = "777"


def _old_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id=OLD_OBJECT_ID,
        title=f"Ectocontrol Navien ({OLD_OBJECT_ID})",
        data={
            "username": "user@example.com",
            "password": "secret",
            "object_id": OLD_OBJECT_ID,
        },
    )


async def test_migrate_v1_keeps_entity_ids(
    hass: HomeAssistant, mock_api: AiohttpClientMocker
) -> None:
    entry = _old_entry()
    entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    old_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, OLD_OBJECT_ID)},
        name="EctoControl v4.0",
    )
    entity_registry = er.async_get(hass)
    climate = entity_registry.async_get_or_create(
        "climate",
        DOMAIN,
        f"{OLD_OBJECT_ID}_heating_climate",
        config_entry=entry,
        device_id=old_device.id,
        suggested_object_id="ectocontrol_v4_0_otoplenie_navien",
    )
    status = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{OLD_OBJECT_ID}_system_state_name",
        config_entry=entry,
        device_id=old_device.id,
        suggested_object_id="obshchii_status_sistemy",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 2
    assert entry.unique_id == str(SYSTEM_ID)
    assert entry.data == {
        "username": "user@example.com",
        "password": "secret",
        "system_id": SYSTEM_ID,
        "token": "fresh-token",
    }
    assert (
        entity_registry.async_get(climate.entity_id).unique_id
        == f"{BOILER_ID}_heating_climate"
    )
    assert (
        entity_registry.async_get(status.entity_id).unique_id
        == f"{BOILER_ID}_system_state_name"
    )
    assert hass.states.get("climate.ectocontrol_v4_0_otoplenie_navien").state == "heat"
    assert hass.states.get("sensor.obshchii_status_sistemy").state == "idle"
    assert device_registry.async_get_device_by_identifier(
        (DOMAIN, str(SYSTEM_ID)), entry.entry_id
    )
    assert not device_registry.async_get_device_by_identifier(
        (DOMAIN, OLD_OBJECT_ID), entry.entry_id
    )


async def test_migrate_v1_fails_without_cabinet(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(LOGIN_URL, status=502)
    entry = _old_entry()
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.MIGRATION_ERROR
    assert entry.version == 1
