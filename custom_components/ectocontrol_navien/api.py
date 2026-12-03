from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    API_TIMEOUT,
    CLASS_SYSTEM,
    COMMAND_SET_SETTINGS,
    COMMAND_TIMEOUT,
    GROUP_DEVICE,
    QUERY_FIELDS,
)

_LOGGER = logging.getLogger(__name__)

AUTH_ERROR_CODES = frozenset({3004, 3009, 3010, 3013})
ERROR_TOO_MANY_ATTEMPTS = 3003


class EctocontrolError(Exception):
    pass


class EctocontrolConnectionError(EctocontrolError):
    pass


class EctocontrolAuthError(EctocontrolError):
    pass


class EctocontrolApiError(EctocontrolError):
    def __init__(self, status: int, code: int | None, message: str) -> None:
        super().__init__(f"HTTP {status}, код {code}: {message}")
        self.status = status
        self.code = code


def object_group(object_type: int) -> int:
    return (object_type >> 24) & 0xFF


def object_class(object_type: int) -> int:
    return (object_type >> 12) & 0xFFF


class EctocontrolClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        token: str | None = None,
        token_callback: Callable[[str], None] | None = None,
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._token = token
        self._token_callback = token_callback

    @property
    def token(self) -> str | None:
        return self._token

    async def async_login(self) -> str:
        try:
            data = await self._raw_request(
                "POST",
                "/auth/login/email",
                {"email": self._email, "password": self._password},
                authorized=False,
            )
        except EctocontrolApiError as err:
            if err.status in (401, 403) or err.code in AUTH_ERROR_CODES:
                raise EctocontrolAuthError(str(err)) from err
            raise

        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            raise EctocontrolConnectionError("Ответ на вход не содержит токена")

        self._token = token
        if self._token_callback is not None:
            self._token_callback(token)
        return token

    async def async_query(
        self, filter_: dict[str, Any], fields: list[str]
    ) -> dict[int, dict[str, Any]]:
        data = await self._request(
            "POST", "/objects/query", {"filter": filter_, "fields": fields}
        )
        objects = data.get("objects") if isinstance(data, dict) else None
        if not isinstance(objects, dict):
            raise EctocontrolConnectionError("Ответ на запрос объектов без objects")
        return {int(key): value for key, value in objects.items()}

    async def async_get_systems(self) -> list[dict[str, Any]]:
        objects = await self.async_query({}, ["name", "type", "serial_number"])
        return [
            obj
            for obj in objects.values()
            if isinstance(obj.get("type"), int)
            and object_group(obj["type"]) == GROUP_DEVICE
            and object_class(obj["type"]) == CLASS_SYSTEM
        ]

    async def async_get_system_objects(
        self, system_id: int
    ) -> dict[int, dict[str, Any]]:
        return await self.async_query({"system_ids": [system_id]}, QUERY_FIELDS)

    async def async_set_settings(
        self, device_id: int, settings: dict[str, Any]
    ) -> str | None:
        data = await self._request(
            "POST",
            f"/devices/{device_id}/command",
            {
                "command": COMMAND_SET_SETTINGS,
                "payload": {"settings": settings},
                "timeout": COMMAND_TIMEOUT,
            },
        )
        return data.get("command_id") if isinstance(data, dict) else None

    async def _request(self, method: str, path: str, body: dict[str, Any]) -> Any:
        if self._token is None:
            await self.async_login()
        try:
            return await self._raw_request(method, path, body)
        except EctocontrolAuthError:
            _LOGGER.debug("Токен отклонён, повторный вход")
            await self.async_login()
            return await self._raw_request(method, path, body)

    async def _raw_request(
        self,
        method: str,
        path: str,
        body: dict[str, Any],
        *,
        authorized: bool = True,
    ) -> Any:
        headers = {"Language": "ru"}
        if authorized:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with self._session.request(
                method,
                API_BASE_URL + path,
                json=body,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=API_TIMEOUT),
            ) as resp:
                if authorized and resp.status == 401:
                    raise EctocontrolAuthError("Токен недействителен")
                if resp.status >= 400:
                    error = await self._api_error(resp)
                    if authorized:
                        _LOGGER.debug(
                            "%s %s %s -> %s %s", method, path, body, resp.status, error
                        )
                    raise error
                data = {} if resp.status == 204 else await resp.json(content_type=None)
                if authorized:
                    _LOGGER.debug(
                        "%s %s %s -> %s %s", method, path, body, resp.status, data
                    )
                return data
        except (TimeoutError, aiohttp.ClientError) as err:
            raise EctocontrolConnectionError(
                f"Ошибка связи с Ectocontrol ({path}): {err}"
            ) from err
        except ValueError as err:
            raise EctocontrolConnectionError(
                f"Некорректный JSON в ответе {path}: {err}"
            ) from err

    @staticmethod
    async def _api_error(resp: aiohttp.ClientResponse) -> EctocontrolApiError:
        code: int | None = None
        message = ""
        try:
            payload = await resp.json(content_type=None)
        except aiohttp.ClientError, ValueError:
            payload = None
        if isinstance(payload, dict):
            raw_code = payload.get("error", payload.get("code"))
            if isinstance(raw_code, int):
                code = raw_code
            errors = payload.get("errors")
            if isinstance(errors, list) and errors:
                message = "; ".join(
                    str(item.get("msg", item)) if isinstance(item, dict) else str(item)
                    for item in errors
                )
        return EctocontrolApiError(resp.status, code, message)
