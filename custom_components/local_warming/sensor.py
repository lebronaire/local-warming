"""A room's readings: air temperature, feels-like, the outdoor adjustment and its status."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LocalWarmingConfigEntry, words
from .entity import RoomEntity
from .room import RoomRunner
from .status import reason, room_state
from .units import house_temperature


@dataclass(frozen=True, kw_only=True)
class RoomSensorDescription(SensorEntityDescription):
    value: Callable[[RoomRunner], float | None]


SENSORS = (
    RoomSensorDescription(
        key="room_temperature",
        translation_key="room_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        value=lambda room: room.room_temperature,
    ),
    RoomSensorDescription(
        key="feels_like",
        translation_key="feels_like",
        device_class=SensorDeviceClass.TEMPERATURE,
        value=lambda room: room.feels_like,
    ),
    RoomSensorDescription(
        key="outdoor_adjustment",
        translation_key="outdoor_adjustment",
        device_class=SensorDeviceClass.TEMPERATURE_DELTA,
        value=lambda room: room.shift,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LocalWarmingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for room_id, room in entry.runtime_data.rooms.items():
        async_add_entities(
            [
                *(RoomSensor(room, description) for description in SENSORS),
                StatusSensor(room),
            ],
            config_subentry_id=room_id,
        )


class RoomSensor(RoomEntity, SensorEntity):
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    entity_description: RoomSensorDescription

    def __init__(self, room: RoomRunner, description: RoomSensorDescription) -> None:
        super().__init__(room, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        value = self.entity_description.value(self.room)
        return None if value is None else round(value, 2)


class StatusSensor(RoomEntity, SensorEntity):
    """How the room is doing, as the panel's room card shows it, for dashboard cards."""

    _attr_translation_key = "status"
    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, room: RoomRunner) -> None:
        super().__init__(room, "status")
        self._attr_options = list(words.STATUS)

    @property
    def native_value(self) -> str:
        return room_state(self.room)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        room = self.room
        decision = room.decision
        comfortable = room.comfortable
        has_range = (
            room.in_control and room.target is not None and comfortable is not None
        )
        hass = self.hass
        return {
            "comfortable_from": house_temperature(
                hass, room.target - comfortable.heat_under
            )
            if has_range
            else None,
            "comfortable_to": house_temperature(
                hass, room.target + comfortable.cool_over
            )
            if has_range
            else None,
            "reason": reason(hass, room) if room.in_control else None,
            "waiting_until": decision.switch_at.isoformat()
            if decision and decision.waiting_for
            else None,
        }
