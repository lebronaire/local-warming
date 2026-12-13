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

# Why the AC is doing what it is in Auto, under the comfortable range on a room's card
# (controller.Decision.reason). The status each one goes with is in REASON_STATES.
REASONS = {
    "cooling": "Cooling until it feels like {target}.",
    "heating": "Heating until it feels like {target}.",
    "fan_first": "Fan first. Cooling starts if that isn't enough.",
    "fan_enough": "The fan is enough for now.",
    "fan_hot_outside": "Fan on. It's hotter outside.",
}
# An AC that is resting: why a side of the comfortable range is at the far side, where
# one is, then where the AC starts (controller.ComfortableRange.why).
RESTING = {
    "idle": ("", ("cool", "heat")),
    "cooling_down": ("Cooling down by itself. ", ("cool",)),
    "warming_up": ("Warming up by itself. ", ("heat",)),
    "just_heated": ("Just heated. ", ("cool",)),
    "just_cooled": ("Just cooled. ", ("heat",)),
}
STARTS = {"cool": "cooling", "heat": "heating"}
# The status a reason belongs under. Any other status says why by itself.
REASON_STATES = {
    "cooling": "cool",
    "heating": "heat",
    "fan_first": "fan_only",
    "fan_enough": "fan_only",
    "fan_hot_outside": "fan_only",
    "idle": "idle",
    "cooling_down": "idle",
    "warming_up": "idle",
    "just_heated": "idle",
    "just_cooled": "idle",
}

# The room's history chart (chart.room_chart): its lines, the dotted line ahead of
# now, and the mark on it where Auto would start the AC. {time} is where the panel
# puts the time of day.
CHART_LINES = {
    "room_temperature": "Room temperature",
    "feels_like": "Feels like",
    "target": "Target",
    "outdoor": "Outside",
}
CHART_FORECAST = "Where it's heading"
CHART_STARTS = {
    "cool": "Cooling starts about {time}",
    "heat": "Heating starts about {time}",
}
CHART_EMPTY = (
    "Nothing to show yet. The chart fills in as Home Assistant records this room."
)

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


def reason(code: str, target: str, starts: dict[str, str]) -> str | None:
    """Why the AC is doing what it is, in one line.

    starts is where cooling and heating start, for each the AC can do: {"cool": "22.5°"}.
    """
    if code in REASONS:
        return REASONS[code].format(target=target)
    if not set(RESTING[code][1]) & set(starts):
        code = "idle"  # the far side is one this AC never starts on
    why, order = RESTING[code]
    said = [(STARTS[mode], starts[mode]) for mode in order if mode in starts]
    if not said:
        return None
    (what, where), *others = said
    line = f"{what.capitalize()} starts at {where}"
    for what, where in others:
        line += f", {what} at {where}"
    return f"{why}{line}."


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
