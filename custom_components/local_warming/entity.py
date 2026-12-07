"""Shared base for a room's entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .room import RoomRunner


class RoomEntity(Entity):
    """An entity on a room's device that updates whenever the room does."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, room: RoomRunner, key: str) -> None:
        self.room = room
        self._attr_unique_id = f"{room.room_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room.room_id)},
            # An AC is often named after its room, so the device says whose it is.
            name=f"{room.name} Local Warming",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.room.add_listener(self.async_write_ha_state))
