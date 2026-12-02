from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfPressure,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import (
    BOILER_STATUS_UNKNOWN,
    BOILER_STATUSES,
    CLASS_BATTERY,
    CLASS_BOILER,
    CLASS_HUMIDITY,
    CLASS_SYSTEM,
    CLASS_TEMPERATURE,
    GROUP_DEVICE,
)
from .coordinator import EctocontrolConfigEntry, EctocontrolCoordinator
from .entity import EctocontrolEntity
from .models import EctoObject

PARALLEL_UPDATES = 0


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _error_code(obj: EctoObject) -> str | None:
    display = obj.get("dashboard.errors.code.display_code")
    if display not in (None, ""):
        return str(display)
    code = obj.get("dashboard.errors.code.error")
    return None if code is None else str(code)


@dataclass(frozen=True, kw_only=True)
class EctocontrolSensorDescription(SensorEntityDescription):
    value_fn: Callable[[EctoObject], StateType]
    exists_fn: Callable[[EctoObject], bool] = lambda obj: True


BOILER_SENSORS: tuple[EctocontrolSensorDescription, ...] = (
    EctocontrolSensorDescription(
        key="coolant_temperature",
        translation_key="coolant_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda obj: _number(obj.get("dashboard.heating.temperature")),
    ),
    EctocontrolSensorDescription(
        key="dwh_temperature",
        translation_key="dhw_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda obj: _number(obj.get("dashboard.dhw.temperature")),
    ),
    EctocontrolSensorDescription(
        key="set_heating_temp",
        translation_key="heating_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda obj: _number(obj.get("settings.coolant.setpoint")),
    ),
    EctocontrolSensorDescription(
        key="set_dwh_temp",
        translation_key="dhw_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda obj: _number(obj.get("settings.dhw.setpoint")),
    ),
    EctocontrolSensorDescription(
        key="error_code",
        translation_key="error_code",
        value_fn=_error_code,
    ),
    EctocontrolSensorDescription(
        key="system_state_name",
        translation_key="boiler_status",
        device_class=SensorDeviceClass.ENUM,
        options=sorted({*BOILER_STATUSES.values(), BOILER_STATUS_UNKNOWN}),
        value_fn=lambda obj: BOILER_STATUSES.get(obj.status, BOILER_STATUS_UNKNOWN),
    ),
    EctocontrolSensorDescription(
        key="burner_modulation",
        translation_key="burner_modulation",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda obj: _number(obj.get("dashboard.burner.modulation")),
        exists_fn=lambda obj: (
            _number(obj.get("dashboard.burner.modulation")) is not None
        ),
    ),
    EctocontrolSensorDescription(
        key="coolant_pressure",
        translation_key="coolant_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.BAR,
        value_fn=lambda obj: _number(obj.get("dashboard.heating.pressure")),
        exists_fn=lambda obj: (
            _number(obj.get("dashboard.heating.pressure")) is not None
        ),
    ),
)

SYSTEM_SENSORS: tuple[EctocontrolSensorDescription, ...] = (
    EctocontrolSensorDescription(
        key="supply_voltage",
        translation_key="supply_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda obj: _number(obj.get("dashboard.voltage.power")),
        exists_fn=lambda obj: _number(obj.get("dashboard.voltage.power")) is not None,
    ),
    EctocontrolSensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda obj: _number(obj.get("dashboard.voltage.battery.1")),
        exists_fn=lambda obj: (
            _number(obj.get("dashboard.voltage.battery.1")) is not None
        ),
    ),
)

DEVICE_SENSORS: dict[int, EctocontrolSensorDescription] = {
    CLASS_TEMPERATURE: EctocontrolSensorDescription(
        key="temperature",
        name=None,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda obj: obj.value,
    ),
    CLASS_HUMIDITY: EctocontrolSensorDescription(
        key="humidity",
        name=None,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda obj: obj.value,
    ),
    CLASS_BATTERY: EctocontrolSensorDescription(
        key="battery",
        name=None,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda obj: obj.value,
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctocontrolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[EctocontrolSensor] = []
    for obj in coordinator.data.values():
        if obj.group != GROUP_DEVICE:
            continue
        if obj.device_class == CLASS_BOILER:
            descriptions: tuple[EctocontrolSensorDescription, ...] = BOILER_SENSORS
        elif obj.device_class == CLASS_SYSTEM:
            descriptions = SYSTEM_SENSORS
        elif obj.device_class in DEVICE_SENSORS:
            descriptions = (DEVICE_SENSORS[obj.device_class],)
        else:
            continue
        entities.extend(
            EctocontrolSensor(coordinator, obj.id, description)
            for description in descriptions
            if description.exists_fn(obj)
        )
    async_add_entities(entities)


class EctocontrolSensor(EctocontrolEntity, SensorEntity):
    entity_description: EctocontrolSensorDescription

    def __init__(
        self,
        coordinator: EctocontrolCoordinator,
        object_id: int,
        description: EctocontrolSensorDescription,
    ) -> None:
        super().__init__(coordinator, object_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        obj = self.obj
        return self.entity_description.value_fn(obj) if obj else None
