from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .api import object_class, object_group


@dataclass(frozen=True, slots=True)
class EctoObject:
    id: int
    name: str
    type: int
    status: int | None
    value: float | None
    dashboard: dict[str, Any] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)
    serial_number: str | None = None
    parent_id: int | None = None
    blocked: bool = False

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> EctoObject:
        state = data.get("state") or {}
        value = state.get("value")
        return cls(
            id=int(data["id"]),
            name=str(data.get("name") or data["id"]),
            type=int(data.get("type") or 0),
            status=state.get("status"),
            value=float(value) if isinstance(value, int | float) else None,
            dashboard=data.get("dashboard") or {},
            settings=data.get("settings") or {},
            serial_number=data.get("serial_number"),
            parent_id=data.get("parent_id"),
            blocked=bool(data.get("blocked")),
        )

    @property
    def group(self) -> int:
        return object_group(self.type)

    @property
    def device_class(self) -> int:
        return object_class(self.type)

    def get(self, path: str) -> Any:
        node: Any = {"dashboard": self.dashboard, "settings": self.settings}
        for key in path.split("."):
            if not isinstance(node, dict) or key not in node:
                return None
            node = node[key]
        return node

    def with_settings(self, update: dict[str, Any]) -> EctoObject:
        return EctoObject(
            id=self.id,
            name=self.name,
            type=self.type,
            status=self.status,
            value=self.value,
            dashboard=self.dashboard,
            settings=_deep_merge(self.settings, update),
            serial_number=self.serial_number,
            parent_id=self.parent_id,
            blocked=self.blocked,
        )


def _deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
