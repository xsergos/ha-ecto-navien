from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CLASS_BOILER,
    CLASS_GAS,
    CLASS_LEAK,
    CLASS_SMOKE,
    CLASS_SYSTEM,
    CLASS_VOLTAGE,
    GROUP_DEVICE,
    STATUS_ALARM,
    STATUS_BOILER_ERROR,
    STATUS_CONNECTED,
    STATUS_VOLTAGE_PRESENT,
)
from .coordinator import EctocontrolConfigEntry, EctocontrolCoordinator
from .entity import EctocontrolEntity
from .models import EctoObject

PARALLEL_UPDATES = 0


def _boiler_error(obj: EctoObject) -> bool:
    code = obj.get("dashboard.errors.code.error")
    return obj.status == STATUS_BOILER_ERROR or (
        isinstance(code, int) and not isinstance(code, bool) and code != 0
    )


def _flag(path: str) -> Callable[[EctoObject], bool | None]:
    def value(obj: EctoObject) -> bool | None:
        flag = obj.get(path)
        return flag if isinstance(flag, bool) else None

    return value


def _has_flag(path: str) -> Callable[[EctoObject], bool]:
    return lambda obj: isinstance(obj.get(path), bool)


@dataclass(frozen=True, kw_only=True)
class EctocontrolBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[EctoObject], bool | None]
    exists_fn: Callable[[EctoObject], bool] = lambda obj: True
    always_available: bool = False


BOILER_BINARY_SENSORS: tuple[EctocontrolBinarySensorDescription, ...] = (
    EctocontrolBinarySensorDescription(
        key="boiler_error",
        translation_key="boiler_error",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=_boiler_error,
    ),
    *(
        EctocontrolBinarySensorDescription(
            key=flag,
            translation_key=flag,
            device_class=BinarySensorDeviceClass.PROBLEM,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_flag(f"dashboard.errors.{flag}"),
            exists_fn=_has_flag(f"dashboard.errors.{flag}"),
        )
        for flag in ("flame", "coolant_overheat", "coolant_low_pressure", "exhaust")
    ),
)

SYSTEM_BINARY_SENSORS: tuple[EctocontrolBinarySensorDescription, ...] = (
    EctocontrolBinarySensorDescription(
        key="connectivity",
        translation_key="connectivity",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda obj: obj.status == STATUS_CONNECTED,
        always_available=True,
    ),
)

ALARM_DEVICE_CLASSES: dict[int, BinarySensorDeviceClass] = {
    CLASS_GAS: BinarySensorDeviceClass.GAS,
    CLASS_LEAK: BinarySensorDeviceClass.MOISTURE,
    CLASS_SMOKE: BinarySensorDeviceClass.SMOKE,
}

DEVICE_BINARY_SENSORS: dict[int, EctocontrolBinarySensorDescription] = {
    **{
        device_class: EctocontrolBinarySensorDescription(
            key="alarm",
            name=None,
            device_class=ha_class,
            value_fn=lambda obj: obj.status == STATUS_ALARM,
        )
        for device_class, ha_class in ALARM_DEVICE_CLASSES.items()
    },
    CLASS_VOLTAGE: EctocontrolBinarySensorDescription(
        key="power",
        name=None,
        device_class=BinarySensorDeviceClass.POWER,
        value_fn=lambda obj: obj.status == STATUS_VOLTAGE_PRESENT,
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctocontrolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[EctocontrolBinarySensor] = []
    for obj in coordinator.data.values():
        if obj.group != GROUP_DEVICE:
            continue
        if obj.device_class == CLASS_BOILER:
            descriptions = BOILER_BINARY_SENSORS
        elif obj.device_class == CLASS_SYSTEM:
            descriptions = SYSTEM_BINARY_SENSORS
        elif obj.device_class in DEVICE_BINARY_SENSORS:
            descriptions = (DEVICE_BINARY_SENSORS[obj.device_class],)
        else:
            continue
        entities.extend(
            EctocontrolBinarySensor(coordinator, obj.id, description)
            for description in descriptions
            if description.exists_fn(obj)
        )
    async_add_entities(entities)


class EctocontrolBinarySensor(EctocontrolEntity, BinarySensorEntity):
    entity_description: EctocontrolBinarySensorDescription

    def __init__(
        self,
        coordinator: EctocontrolCoordinator,
        object_id: int,
        description: EctocontrolBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, object_id, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        if self.entity_description.always_available:
            return self.coordinator.last_update_success and self.obj is not None
        return super().available

    @property
    def is_on(self) -> bool | None:
        obj = self.obj
        return self.entity_description.value_fn(obj) if obj else None
