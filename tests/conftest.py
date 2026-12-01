from __future__ import annotations

import copy
import json
import logging
import re
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.ectocontrol_navien.const import (
    API_BASE_URL,
    CONF_SYSTEM_ID,
    CONF_TOKEN,
    DOMAIN,
)

FIXTURES = Path(__file__).parent / "fixtures"
DEPRECATION_PATTERN = re.compile(
    r"deprecat|will stop working|detected that custom integration", re.IGNORECASE
)

SYSTEM_ID = 1000
BOILER_ID = 1002
QUERY_URL = f"{API_BASE_URL}/objects/query"
LOGIN_URL = f"{API_BASE_URL}/auth/login/email"
COMMAND_URL = f"{API_BASE_URL}/devices/{BOILER_ID}/command"


@pytest.fixture(autouse=True)
def no_deprecation_reports(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    caplog.set_level(logging.WARNING)
    yield
    reports = [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and DEPRECATION_PATTERN.search(record.getMessage())
    ]
    assert not reports, reports


@pytest.fixture
def system_objects() -> dict[str, Any]:
    return json.loads((FIXTURES / "system_objects.json").read_text(encoding="utf-8"))


@pytest.fixture
def mock_api(
    aioclient_mock: AiohttpClientMocker, system_objects: dict[str, Any]
) -> AiohttpClientMocker:
    aioclient_mock.post(LOGIN_URL, json={"token": "fresh-token"})
    aioclient_mock.post(QUERY_URL, json=system_objects)
    aioclient_mock.post(COMMAND_URL, json={"command_id": "cmd-1"})
    return aioclient_mock


def with_status(objects: dict[str, Any], object_id: int, status: int) -> dict[str, Any]:
    data = copy.deepcopy(objects)
    data["objects"][str(object_id)]["state"]["status"] = status
    return data


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=str(SYSTEM_ID),
        title="EctoControl v4.0",
        data={
            "username": "user@example.com",
            "password": "secret",
            CONF_SYSTEM_ID: SYSTEM_ID,
            CONF_TOKEN: "stored-token",
        },
    )
