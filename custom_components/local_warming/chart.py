"""A room's history chart: what it felt like, what it was set to and when the AC ran.

Read from Home Assistant's own history of the room's sensors and thermostat, so Local
Warming keeps no second copy. Everything is in the house's units, ready to draw.
"""

import math
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.components.recorder import get_instance, history
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from . import words
from .house import celsius
from .room import RoomRunner
from .status import room_entity
from .units import house_temperature

# How far back the chart can look, in hours: six hours, a day, three days, a week.
SPANS = (6, 24, 72, 168)
# The most points a line is drawn from. More than this is averaged down.
MOST_POINTS = 500
RUNNING = ("cool", "heat", "fan_only")


async def room_chart(hass: HomeAssistant, room: RoomRunner, hours: int) -> dict:
    """The room's lines, when its AC ran and where it is heading, over the last hours."""
    end = dt_util.utcnow()
    start = end - timedelta(hours=hours)
    entities = {
        "room_temperature": room_entity(hass, room, "sensor", "room_temperature"),
        "feels_like": room_entity(hass, room, "sensor", "feels_like"),
        "target": room_entity(hass, room, "climate", "thermostat"),
        "outdoor": room.house.outdoor_temperature,
        "status": room_entity(hass, room, "sensor", "status"),
    }
    wanted = [entity for entity in entities.values() if entity]
    states: dict[str, list[State]] = {}
    if "recorder" in hass.config.components:
        states = await get_instance(hass).async_add_executor_job(
            partial(
                history.get_significant_states,
                hass,
                start,
                end,
                wanted,
                significant_changes_only=False,
            )
        )
    lines = []
    for key, name in words.CHART_LINES.items():
        points = _points(hass, key, states.get(entities[key], []), start)
        if points:
            lines.append(
                {"key": key, "name": name, "step": key == "target", "points": points}
            )
    return {
        "start": _ms(start),
        "end": _ms(end),
        "unit": hass.config.units.temperature_unit,
        "lines": lines,
        "running": _running(states.get(entities["status"], []), start, end),
        "forecast": _forecast(hass, room, end),
        "empty": None if lines else words.CHART_EMPTY,
    }


def _ms(time: datetime) -> int:
    return round(time.timestamp() * 1000)


def _value(hass: HomeAssistant, key: str, state: State) -> float | None:
    """One reading in the house's units. The target is the thermostat's own number,
    which Home Assistant already keeps in them."""
    if key == "target":
        target = state.attributes.get(ATTR_TEMPERATURE)
        return None if target is None else round(float(target), 1)
    return house_temperature(hass, celsius(hass, state))


def _points(
    hass: HomeAssistant, key: str, states: list[State], start: datetime
) -> list[list[float]]:
    """A line's points, oldest first: [time in ms, value], each value once.

    A state from before the chart starts is drawn from its start. Past the most a
    line is drawn from, neighbours are averaged.
    """
    points: list[list[float]] = []
    for state in states:
        value = _value(hass, key, state)
        if value is not None and (not points or points[-1][1] != value):
            points.append([_ms(max(state.last_updated, start)), value])
    size = max(1, math.ceil(len(points) / MOST_POINTS))
    return [
        [
            round(sum(at for at, _ in group) / len(group)),
            round(sum(value for _, value in group) / len(group), 1),
        ]
        for group in (points[i : i + size] for i in range(0, len(points), size))
    ]


def _running(
    states: list[State], start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """When the AC was cooling, heating or on fan only, from the room's status."""
    # A status recorded again with the same word is the same run: only its reason
    # or its range changed.
    changes = [
        state
        for before, state in zip([None, *states], states, strict=False)
        if before is None or before.state != state.state
    ]
    spans = []
    ends = [*(state.last_changed for state in changes[1:]), end]
    for state, until in zip(changes, ends, strict=False):
        if state.state in RUNNING:
            spans.append(
                {
                    "mode": state.state,
                    "name": words.STATUS[state.state],
                    "from": _ms(max(state.last_changed, start)),
                    "to": _ms(until),
                }
            )
    return spans


def _forecast(
    hass: HomeAssistant, room: RoomRunner, now: datetime
) -> dict[str, Any] | None:
    """Where the room is heading, as a line from now and a mark where Auto starts."""
    heading = room.forecast(now)
    if heading is None:
        return None
    starts = None
    if heading.starts is not None:
        starts = {
            "mode": heading.starts,
            "text": words.CHART_STARTS[heading.starts],
            "at": _ms(heading.starts_at),
        }
    return {
        "name": words.CHART_FORECAST,
        "from": [_ms(now), house_temperature(hass, room.feels_like)],
        "to": [_ms(heading.until), house_temperature(hass, heading.feels_like)],
        "starts": starts,
    }
