from __future__ import annotations

from typing import Any

from homeassistant.components.water_heater import (
    STATE_GAS,
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PRECISION_WHOLE,
    STATE_OFF,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .climate import _as_float
from .const import CLASS_BOILER, DOMAIN, GROUP_DEVICE
from .coordinator import EctocontrolConfigEntry, EctocontrolCoordinator
from .entity import EctocontrolEntity

DEFAULT_MIN_TEMP = 35.0
DEFAULT_MAX_TEMP = 60.0

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctocontrolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        EctocontrolDhw(coordinator, obj.id)
        for obj in coordinator.data.values()
        if obj.group == GROUP_DEVICE and obj.device_class == CLASS_BOILER
    )


class EctocontrolDhw(EctocontrolEntity, WaterHeaterEntity):
    _attr_translation_key = "dhw"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_WHOLE
    _attr_target_temperature_step = 1.0
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE | WaterHeaterEntityFeature.ON_OFF
    )

    def __init__(self, coordinator: EctocontrolCoordinator, object_id: int) -> None:
        super().__init__(coordinator, object_id, "dhw")

    def _get(self, path: str) -> Any:
        obj = self.obj
        return obj.get(path) if obj else None

    @property
    def current_operation(self) -> str:
        return STATE_GAS if self._get("settings.global.dhw") else STATE_OFF

    @property
    def native_current_temperature(self) -> float | None:
        return _as_float(self._get("dashboard.dhw.temperature"))

    @property
    def native_target_temperature(self) -> float | None:
        return _as_float(self._get("settings.dhw.setpoint"))

    @property
    def min_temp(self) -> float:
        return _as_float(self._get("settings.dhw.min")) or DEFAULT_MIN_TEMP

    @property
    def max_temp(self) -> float:
        return _as_float(self._get("settings.dhw.max")) or DEFAULT_MAX_TEMP

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        setpoint = round(temperature)
        if not self.min_temp <= setpoint <= self.max_temp:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="setpoint_out_of_range",
                translation_placeholders={
                    "value": str(setpoint),
                    "min": str(int(self.min_temp)),
                    "max": str(int(self.max_temp)),
                },
            )
        await self.coordinator.async_set_settings(
            self._object_id, {"dhw": {"setpoint": setpoint}}
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_settings(
            self._object_id, {"global": {"dhw": True}}
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_settings(
            self._object_id, {"global": {"dhw": False}}
        )
