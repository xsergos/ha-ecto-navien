from __future__ import annotations

import copy
from typing import Any

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.ectocontrol_navien.const import DOMAIN

from .conftest import LOGIN_URL, QUERY_URL, SYSTEM_ID

CREDENTIALS = {"username": "user@example.com", "password": "secret"}


async def test_user_flow_single_system(
    hass: HomeAssistant, mock_api: AiohttpClientMocker
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "EctoControl v4.0 (TESTSYS00001)"
    assert result["data"] == {
        **CREDENTIALS,
        "system_id": SYSTEM_ID,
        "token": "fresh-token",
    }
    assert result["result"].unique_id == str(SYSTEM_ID)


async def test_user_flow_choose_system(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    system_objects: dict[str, Any],
) -> None:
    data = copy.deepcopy(system_objects)
    second = copy.deepcopy(data["objects"][str(SYSTEM_ID)])
    second.update({"id": 2000, "name": "Дача", "serial_number": "TESTSYS00002"})
    data["objects"]["2000"] = second
    aioclient_mock.post(LOGIN_URL, json={"token": "fresh-token"})
    aioclient_mock.post(QUERY_URL, json=data)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "system"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"system_id": "2000"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["system_id"] == 2000
    assert result["title"] == "Дача (TESTSYS00002)"


async def test_user_flow_invalid_auth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(LOGIN_URL, status=400, json={"error": 3004})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_too_many_attempts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(LOGIN_URL, status=429, json={"error": 3003})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["errors"] == {"base": "too_many_attempts"}


async def test_user_flow_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(LOGIN_URL, status=502)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_no_systems(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(LOGIN_URL, json={"token": "fresh-token"})
    aioclient_mock.post(QUERY_URL, json={"objects": {}})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_systems"


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_flow(
    hass: HomeAssistant, mock_api: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "user@example.com", "password": "new-secret"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data["password"] == "new-secret"
    assert config_entry.data["token"] == "fresh-token"
