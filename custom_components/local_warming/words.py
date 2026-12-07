"""Plain words for what Local Warming does, for the logbook and the panel.

Pure: no Home Assistant imports. Temperatures arrive already formatted for the house.
"""

from typing import Any

MODE_NAMES = {
    "off": "Off",
    "auto": "Auto",
    "heat": "Heat",
    "cool": "Cool",
    "fan_only": "Fan only",
}

# How recent weather changes how a room feels, under Why it feels like (status.room_status).
# After warm weather people are used to warmth, so a room feels cooler; after cold, warmer.
WEATHER_EFFECT = {
    "none": "No change",
    "cooler": "Feels {difference} cooler",
    "warmer": "Feels {difference} warmer",
}

# The wait between heating and cooling, on a room's card (controller.Decision.waiting_for).
# {time} is where the panel counts down.
WAITS = {
    "heat": "Heating starts in {time}. Going straight from cooling to heating can damage the AC.",
    "cool": "Cooling starts in {time}. Going straight from heating to cooling can damage the AC.",
}

# Everyone has left and the room hasn't gone Away yet, on a room's card
# (room.RoomRunner.away_at). {time} is where the card counts down.
# A few words, so they fit beside the mode and fan.
AWAY_SOON = "Away in {time}"

FAN_SPEED_NAMES = {
    "quiet": "Quiet",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "turbo": "Turbo",
}

# The label on a room's card (status.room_status).
STATUS = {
    "offline": "Offline",
    "stopped": "Stopped",
    "no_reading": "No reading",
    "off": "Off",
    "manual": "Manual",
    "away": "Away",
    "normal_ac": "Disabled",
    "cool": "Cooling",
    "heat": "Heating",
    "fan_only": "Fan only",
    # Waiting to switch between heating and cooling: what is coming.
    "cool_soon": "Cooling soon",
    "heat_soon": "Heating soon",
    "idle": "Idle",
}


def mode_name(mode: str) -> str:
    return MODE_NAMES.get(mode, mode.replace("_", " ").capitalize())


def describe_change(record: dict[str, Any], target: str | None = None) -> str:
    """A target change, as the logbook and the panel show it."""
    where = " on the AC" if record["direct"] else ""
    change = record["change"]
    if change == "target":
        return (
            f"set to feel like {target or format(record['target_after'], 'g')}{where}"
        )
    if change == "mode":
        return f"switched to {mode_name(record['mode']).lower()}{where}"
    if change == "fan":
        return f"fan set to {record['fan_mode']}{where}"
    if change == "away":
        return "AC off because everyone's away"
    if change == "no_reading":
        return "AC off because no temperature sensor is sending readings"
    if change == "home":
        return "back to Auto because someone's home"
    if change == "control_off":
        return "Local Warming turned off, so the AC works like a normal AC"
    if change == "switch_now":
        return "switched now, without the wait that protects the AC"
    if change == "safety_stop":
        return "stopped, because the AC was being changed too often"
    if change == "control_on":
        return "Local Warming turned back on"
    return "resumed"
