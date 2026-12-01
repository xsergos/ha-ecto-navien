from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, UNAVAILABLE_STATUSES
from .coordinator import EctocontrolCoordinator
from .models import EctoObject


class EctocontrolEntity(CoordinatorEntity[EctocontrolCoordinator]):
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EctocontrolCoordinator, object_id: int, key: str
    ) -> None:
        super().__init__(coordinator)
        self._object_id = object_id
        self._attr_unique_id = f"{object_id}_{key}"
        obj = coordinator.data[object_id]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(object_id))},
            name=obj.name,
            manufacturer=MANUFACTURER,
            serial_number=obj.serial_number,
            via_device_id=(
                None
                if object_id == coordinator.system_id
                else coordinator.system_device_id
            ),
        )

    @property
    def obj(self) -> EctoObject | None:
        return self.coordinator.data.get(self._object_id)

    @property
    def available(self) -> bool:
        obj = self.obj
        return (
            super().available
            and obj is not None
            and obj.status not in UNAVAILABLE_STATUSES
        )
