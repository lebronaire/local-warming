"""Every target change, kept for learning later."""

from typing import Any

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, EVENT_CHANGE

SAVE_DELAY = 5  # seconds; each save rewrites the file


class History:
    """One file per room in Home Assistant's integration storage."""

    def __init__(self, hass: HomeAssistant, room_id: str) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.history_{room_id}"
        )
        self.records: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        saved = await self._store.async_load()
        self.records = saved["records"] if saved else []

    async def async_save(self) -> None:
        await self._store.async_save({"records": self.records})

    def add(self, record: dict[str, Any], context: Context | None) -> None:
        """Keep the record and fire the change event, so it shows in the logbook."""
        self.records.append(record)
        self._store.async_delay_save(lambda: {"records": self.records}, SAVE_DELAY)
        self.hass.bus.async_fire(EVENT_CHANGE, record, context=context)
