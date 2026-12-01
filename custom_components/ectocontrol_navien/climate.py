from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CLASS_BOILER,
    DOMAIN,
    GROUP_DEVICE,
    HEATING_TEMP_STEP,
    STATUS_HEATING,
)
from .coordinator import EctocontrolConfigEntry, EctocontrolCoordinator
from .entity import EctocontrolEntity

DEFAULT_MIN_TEMP = 40.0
DEFAULT_MAX_TEMP = 80.0

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctocontrolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        EctocontrolHeatingClimate(coordinator, obj.id)
        for obj in coordinator.data.values()
        if obj.group == GROUP_DEVICE and obj.device_class == CLASS_BOILER
    )


class EctocontrolHeatingClimate(EctocontrolEntity, ClimateEntity):
    _attr_translation_key = "heating"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = float(HEATING_TEMP_STEP)
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: EctocontrolCoordinator, object_id: int) -> None:
        super().__init__(coordinator, object_id, "heating_climate")

    def _get(self, path: str) -> Any:
        obj = self.obj
        return obj.get(path) if obj else None

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.HEAT if self._get("settings.global.coolant") else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        if not self._get("settings.global.coolant"):
            return HVACAction.OFF
        obj = self.obj
        if (obj and obj.status == STATUS_HEATING) or self._get(
            "dashboard.heating.is_active"
        ):
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def native_current_temperature(self) -> float | None:
        return _as_float(self._get("dashboard.heating.temperature"))

    @property
    def native_target_temperature(self) -> float | None:
        return _as_float(self._get("settings.coolant.setpoint"))

    @property
    def min_temp(self) -> float:
        return _as_float(self._get("settings.coolant.min")) or DEFAULT_MIN_TEMP

    @property
    def max_temp(self) -> float:
        return _as_float(self._get("settings.coolant.max")) or DEFAULT_MAX_TEMP

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self.coordinator.async_set_settings(
            self._object_id, {"global": {"coolant": hvac_mode == HVACMode.HEAT}}
        )

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            setpoint = int(round(temperature / HEATING_TEMP_STEP) * HEATING_TEMP_STEP)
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
                self._object_id, {"coolant": {"setpoint": setpoint}}
            )
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(hvac_mode)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
