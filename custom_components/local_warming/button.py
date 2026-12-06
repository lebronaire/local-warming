"""Resume and Switch now for dashboard cards, as on the panel's room card."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LocalWarmingConfigEntry
from .entity import RoomEntity
from .room import RoomRunner
from .status import manual_changes


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LocalWarmingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for room_id, room in entry.runtime_data.rooms.items():
        async_add_entities(
            [ResumeButton(room), SwitchNowButton(room)], config_subentry_id=room_id
        )


class ResumeButton(RoomEntity, ButtonEntity):
    """Mode and fan back to Auto. Nothing to do while both are already Auto."""

    _attr_translation_key = "resume"

    def __init__(self, room: RoomRunner) -> None:
        super().__init__(room, "resume")

    async def async_press(self) -> None:
        if manual_changes(self.room) or self.room.safety_stop_at is not None:
            await self.room.async_resume(self._context)


class SwitchNowButton(RoomEntity, ButtonEntity):
    """Skip the wait between heating and cooling, this once. Nothing to do with no wait."""

    _attr_translation_key = "switch_now"

    def __init__(self, room: RoomRunner) -> None:
        super().__init__(room, "switch_now")

    async def async_press(self) -> None:
        decision = self.room.decision
        if decision and decision.waiting_for:
            await self.room.async_switch_now(self._context)
