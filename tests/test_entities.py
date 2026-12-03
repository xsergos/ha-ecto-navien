from __future__ import annotations

import copy
from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.ectocontrol_navien.const import DOMAIN

from .conftest import (
    BOILER_ID,
    COMMAND_URL,
    LOGIN_URL,
    QUERY_URL,
    with_status,
)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return entity_id


def _commands(aioclient_mock: AiohttpClientMocker) -> list[dict[str, Any]]:
    return [
        call[2] for call in aioclient_mock.mock_calls if str(call[1]) == COMMAND_URL
    ]


async def test_setup_creates_entities(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    climate = hass.states.get(
        _entity_id(hass, "climate", f"{BOILER_ID}_heating_climate")
    )
    assert climate.state == HVACMode.HEAT
    assert climate.attributes["current_temperature"] == 70
    assert climate.attributes["temperature"] == 60
    assert climate.attributes["min_temp"] == 40
    assert climate.attributes["max_temp"] == 80
    assert climate.attributes["target_temp_step"] == 10
    assert climate.attributes["hvac_action"] == HVACAction.IDLE

    dhw = hass.states.get(_entity_id(hass, "water_heater", f"{BOILER_ID}_dhw"))
    assert dhw.state == "gas"
    assert dhw.attributes["temperature"] == 45
    assert dhw.attributes["current_temperature"] == 44

    def sensor(unique_id: str) -> str:
        return hass.states.get(_entity_id(hass, "sensor", unique_id)).state

    def binary(unique_id: str) -> str:
        return hass.states.get(_entity_id(hass, "binary_sensor", unique_id)).state

    assert sensor(f"{BOILER_ID}_coolant_temperature") == "70.0"
    assert sensor(f"{BOILER_ID}_set_heating_temp") == "60.0"
    for key in ("set_heating_temp", "set_dwh_temp"):
        state = hass.states.get(_entity_id(hass, "sensor", f"{BOILER_ID}_{key}"))
        assert state.attributes["state_class"] == "measurement"
    assert sensor(f"{BOILER_ID}_system_state_name") == "idle"
    assert sensor(f"{BOILER_ID}_error_code") == "0"
    assert sensor("1003_temperature") == "25.4"
    assert sensor("1006_temperature") == "45.2"
    assert sensor("1007_temperature") == "25.8"
    assert sensor("1008_battery") == "100.0"
    assert sensor("1000_supply_voltage") == "14.2"
    assert binary("1010_alarm") == STATE_OFF
    assert binary("1009_power") == STATE_ON
    assert binary("1000_connectivity") == STATE_ON
    assert binary(f"{BOILER_ID}_boiler_error") == STATE_OFF

    registry = er.async_get(hass)
    unique_ids = {
        entry.unique_id
        for entry in er.async_entries_for_config_entry(registry, config_entry.entry_id)
    }
    assert not any(uid.startswith(("1001_", "1004_")) for uid in unique_ids)
    assert f"{BOILER_ID}_burner_modulation" not in unique_ids
    assert f"{BOILER_ID}_coolant_pressure" not in unique_ids

    assert not [
        issue
        for (domain, _), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN or DOMAIN in str(issue.translation_placeholders)
    ]

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_gas_alarm_and_lost_sensor(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    system_objects: dict[str, Any],
    config_entry: MockConfigEntry,
) -> None:
    data = with_status(with_status(system_objects, 1010, 8), 1006, 0)
    aioclient_mock.post(QUERY_URL, json=data)
    await _setup(hass, config_entry)

    gas = hass.states.get(_entity_id(hass, "binary_sensor", "1010_alarm"))
    assert gas.state == STATE_ON
    assert gas.attributes["device_class"] == "gas"
    pipe = hass.states.get(_entity_id(hass, "sensor", "1006_temperature"))
    assert pipe.state == "unavailable"


async def test_set_heating_setpoint_rounds_to_ten(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "climate", f"{BOILER_ID}_heating_climate")

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {ATTR_ENTITY_ID: entity_id, "temperature": 54},
        blocking=True,
    )

    assert _commands(mock_api)[-1] == {
        "command": 0,
        "payload": {"settings": {"coolant": {"setpoint": 50}}},
        "timeout": 300,
    }
    assert hass.states.get(entity_id).attributes["temperature"] == 50


async def test_set_heating_setpoint_out_of_range(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "climate", f"{BOILER_ID}_heating_climate")

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {ATTR_ENTITY_ID: entity_id, "temperature": 95},
            blocking=True,
        )
    assert not _commands(mock_api)


async def test_heating_off(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "climate", f"{BOILER_ID}_heating_climate")

    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {ATTR_ENTITY_ID: entity_id, "hvac_mode": HVACMode.OFF},
        blocking=True,
    )

    assert _commands(mock_api)[-1]["payload"] == {
        "settings": {"global": {"coolant": False}}
    }
    assert hass.states.get(entity_id).state == HVACMode.OFF


async def test_dhw_setpoint_and_off(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "water_heater", f"{BOILER_ID}_dhw")

    await hass.services.async_call(
        "water_heater",
        "set_temperature",
        {ATTR_ENTITY_ID: entity_id, "temperature": 40},
        blocking=True,
    )
    await hass.services.async_call(
        "water_heater", "turn_off", {ATTR_ENTITY_ID: entity_id}, blocking=True
    )

    commands = _commands(mock_api)
    assert commands[-2]["payload"] == {"settings": {"dhw": {"setpoint": 40}}}
    assert commands[-1]["payload"] == {"settings": {"global": {"dhw": False}}}
    assert hass.states.get(entity_id).state == STATE_OFF


async def test_expired_token_relogin(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    system_objects: dict[str, Any],
    config_entry: MockConfigEntry,
) -> None:
    calls = {"query": 0}

    async def query(method: str, url: Any, data: Any) -> Any:
        calls["query"] += 1
        if calls["query"] == 1:
            return AiohttpClientMockResponse(
                method, url, status=401, json={"error": 3009}
            )
        return AiohttpClientMockResponse(method, url, json=system_objects)

    aioclient_mock.post(LOGIN_URL, json={"token": "fresh-token"})
    aioclient_mock.post(QUERY_URL, side_effect=query)
    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.data["token"] == "fresh-token"


async def test_rejected_credentials_start_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    aioclient_mock.post(QUERY_URL, status=401, json={"error": 3009})
    aioclient_mock.post(LOGIN_URL, status=400, json={"error": 3004})
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_cabinet_unavailable_retries(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    aioclient_mock.post(QUERY_URL, status=502)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_pending_setpoint_held_until_applied_or_expired(
    hass: HomeAssistant,
    mock_api: AiohttpClientMocker,
    system_objects: dict[str, Any],
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    entity_id = _entity_id(hass, "climate", f"{BOILER_ID}_heating_climate")

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {ATTR_ENTITY_ID: entity_id, "temperature": 50},
        blocking=True,
    )
    await coordinator.async_refresh()
    assert hass.states.get(entity_id).attributes["temperature"] == 50

    freezer.tick(timedelta(seconds=301))
    await coordinator.async_refresh()
    assert hass.states.get(entity_id).attributes["temperature"] == 60
    assert "не применена" in caplog.text

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {ATTR_ENTITY_ID: entity_id, "temperature": 50},
        blocking=True,
    )
    applied = copy.deepcopy(system_objects)
    applied["objects"][str(BOILER_ID)]["settings"]["coolant"]["setpoint"] = 50
    mock_api.clear_requests()
    mock_api.post(QUERY_URL, json=applied)
    await coordinator.async_refresh()
    assert hass.states.get(entity_id).attributes["temperature"] == 50
    assert not coordinator._pending
