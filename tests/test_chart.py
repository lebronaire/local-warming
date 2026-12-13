"""A room's history chart, read from Home Assistant's own history."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from custom_components.local_warming import chart

from .conftest import (
    OUTDOOR,
    STATUS,
    THERMOSTAT,
    make_entry,
    only,
    set_mode,
    set_outdoor,
    set_sensors,
    set_target,
    setup_entry,
    tick,
)

FEELS_LIKE = "sensor.living_room_local_warming_feels_like"
ROOM_TEMPERATURE = "sensor.living_room_local_warming_room_temperature"
DEGREES = {"unit_of_measurement": "°C"}


@pytest.fixture
async def room(hass: HomeAssistant, fake_ac):
    set_sensors(hass, temperature=22, humidity=65)
    set_outdoor(hass, 30)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    return only(entry)


def recorded(hass: HomeAssistant, states: dict[str, list[State]]):
    """Home Assistant's history holding these states, whatever is asked for."""
    hass.config.components.add("recorder")

    async def executor_job(job):
        asked = job.args[3]
        return {entity: found for entity, found in states.items() if entity in asked}

    recorder = MagicMock(async_add_executor_job=executor_job)
    return patch.object(chart, "get_instance", return_value=recorder)


def ago(hours: float):
    return dt_util.utcnow() - timedelta(hours=hours)


def state(entity: str, value: str, hours: float, **attributes) -> State:
    """A state as Home Assistant's history hands it over: fewer fields than a live one."""
    at = ago(hours)
    return SimpleNamespace(
        entity_id=entity,
        state=value,
        attributes=attributes,
        last_changed=at,
        last_updated=at,
    )


def ms(hours: float) -> int:
    return round(ago(hours).timestamp() * 1000)


async def test_the_chart_draws_the_rooms_lines_from_history(hass, room, freezer):
    states = {
        FEELS_LIKE: [
            state(FEELS_LIKE, "22.5", 30, **DEGREES),  # from before the chart starts
            state(FEELS_LIKE, "22.5", 20, **DEGREES),  # no change: not another point
            state(FEELS_LIKE, "unavailable", 12),
            state(FEELS_LIKE, "23.04", 6, **DEGREES),
        ],
        ROOM_TEMPERATURE: [state(ROOM_TEMPERATURE, "22", 5, **DEGREES)],
        THERMOSTAT: [
            state(THERMOSTAT, "auto", 10, temperature=22),
            state(THERMOSTAT, "auto", 4, temperature=23.5),
            state(THERMOSTAT, "auto", 3),  # no target for a moment
        ],
        OUTDOOR: [state(OUTDOOR, "31", 8, **DEGREES)],
        STATUS: [
            state(STATUS, "cool", 30),
            state(STATUS, "idle", 20),
            state(STATUS, "fan_only", 2),
            state(STATUS, "fan_only", 1.5),  # only its reason changed: the same run
            state(STATUS, "heat", 1),
        ],
    }
    with recorded(hass, states):
        result = await chart.room_chart(hass, room, 24)
    assert (result["start"], result["end"], result["unit"]) == (ms(24), ms(0), "°C")
    assert result["empty"] is None
    assert result["lines"] == [
        {
            "key": "room_temperature",
            "name": "Room temperature",
            "step": False,
            "points": [[ms(5), 22]],
        },
        {
            "key": "feels_like",
            "name": "Feels like",
            "step": False,
            "points": [[ms(24), 22.5], [ms(6), 23]],
        },
        {
            "key": "target",
            "name": "Target",
            "step": True,
            "points": [[ms(10), 22], [ms(4), 23.5]],
        },
        {"key": "outdoor", "name": "Outside", "step": False, "points": [[ms(8), 31]]},
    ]
    assert result["running"] == [
        {"mode": "cool", "name": "Cooling", "from": ms(24), "to": ms(20)},
        {"mode": "fan_only", "name": "Fan only", "from": ms(2), "to": ms(1)},
        {"mode": "heat", "name": "Heating", "from": ms(1), "to": ms(0)},
    ]


async def test_a_long_line_is_averaged_down(hass, room, freezer):
    """A week of a sensor that moves a lot: 1,200 readings become 400 points."""
    readings = [
        state(FEELS_LIKE, str(20 + (i % 3)), 160 - i / 10, **DEGREES)
        for i in range(1200)
    ]
    with recorded(hass, {FEELS_LIKE: readings}):
        result = await chart.room_chart(hass, room, 168)
    (line,) = result["lines"]
    assert len(line["points"]) == 400
    assert line["points"][0] == [ms(160 - 0.1), 21]  # the mean of 20, 21 and 22


async def test_the_chart_is_in_the_houses_units(hass, room, freezer):
    hass.config.units = US_CUSTOMARY_SYSTEM
    states = {OUTDOOR: [state(OUTDOOR, "30", 2, **DEGREES)]}
    with recorded(hass, states):
        result = await chart.room_chart(hass, room, 24)
    assert result["unit"] == "°F"
    assert result["lines"][0]["points"] == [[ms(2), 86]]


async def test_the_chart_says_where_the_room_is_heading(hass, room, freezer):
    """A room Auto is resting, feeling a little warmer every few minutes."""
    await set_target(hass, room.feels_like)
    assert room.forecast(dt_util.utcnow()) is None  # nothing to compare with yet
    await tick(hass, freezer, 5)
    set_sensors(hass, temperature=22.1, humidity=65)
    await tick(hass, freezer, 15)
    set_sensors(hass, temperature=22.3, humidity=65)
    await hass.async_block_till_done()
    result = await chart.room_chart(hass, room, 24)
    heading = result["forecast"]
    now = result["end"]
    assert heading["name"] == "Where it's heading"
    assert heading["from"] == [now, round(room.feels_like, 1)]
    assert heading["to"][0] == now + 3600 * 1000
    assert heading["to"][1] > heading["from"][1]
    assert heading["starts"]["mode"] == "cool"
    assert heading["starts"]["text"] == "Cooling starts about {time}"
    assert now < heading["starts"]["at"] < heading["to"][0]
    # A room going nowhere is heading nowhere: a line, and nothing starts.
    await tick(hass, freezer, 31)
    result = await chart.room_chart(hass, room, 24)
    assert result["forecast"]["starts"] is None
    assert result["forecast"]["to"][1] == result["forecast"]["from"][1]
    # Only while Auto is running the room: a room that is Off has no forecast.
    await set_mode(hass, "off")
    assert (await chart.room_chart(hass, room, 24))["forecast"] is None
