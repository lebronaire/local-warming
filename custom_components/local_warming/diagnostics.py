"""Diagnostics download: settings, room state and the full history."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from . import LocalWarmingConfigEntry
from .const import DOMAIN
from .room import RoomRunner

# Who lives here and who changed what: left out, since downloads get shared.
PRIVATE = {"people", "user_id"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LocalWarmingConfigEntry
) -> dict[str, Any]:
    data = entry.runtime_data
    return _house(entry) | {
        "rooms": {room.name: _room(room) for room in data.rooms.values()},
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: LocalWarmingConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    """One room's diagnostics, from its device page; the house's settings with it."""
    room_id = next(key for domain, key in device.identifiers if domain == DOMAIN)
    room = entry.runtime_data.rooms.get(room_id)
    return _house(entry) | {
        "room": None if room is None else {"name": room.name} | _room(room)
    }


def _house(entry: LocalWarmingConfigEntry) -> dict[str, Any]:
    return {
        "house": {
            **async_redact_data(entry.data, PRIVATE),
            "running_average": entry.runtime_data.house.running_average,
        },
        "house_defaults": dict(entry.options),
    }


def _room(room: RoomRunner) -> dict[str, Any]:
    return {
        "settings": room.settings,
        "target": room.target,
        "feels_like": room.feels_like,
        "mode": room.mode,
        "fan_mode": room.fan_mode,
        "comfortable": None if room.comfortable is None else asdict(room.comfortable),
        "reason": room.decision.reason if room.decision else None,
        "history": async_redact_data(room.history.records, PRIVATE),
    }
