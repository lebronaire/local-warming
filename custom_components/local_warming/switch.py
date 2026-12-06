"""Local Warming on or off for a room."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LocalWarmingConfigEntry
from .entity import RoomEntity
from .room import RoomRunner


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LocalWarmingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for room_id, room in entry.runtime_data.rooms.items():
        async_add_entities([ControlSwitch(room)], config_subentry_id=room_id)


class ControlSwitch(RoomEntity, SwitchEntity):
    """On: Local Warming runs the AC. Off: the thermostat works like a normal AC's."""

    _attr_translation_key = "control"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, room: RoomRunner) -> None:
        super().__init__(room, "control")

    @property
    def is_on(self) -> bool:
        return self.room.in_control

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.room.async_set_control(True, self._context)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.room.async_set_control(False, self._context)
