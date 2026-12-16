"""When a check runs, and that it reads everything afresh."""

from datetime import timedelta
from unittest.mock import patch

from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.util import dt as dt_util

from custom_components.local_warming import comfort
from custom_components.local_warming.room import RoomRunner

from .conftest import (
    AC,
    HUMIDITY,
    TEMP,
    FakeAc,
    make_entry,
    only,
    set_mode,
    set_sensors,
    set_target,
    setup_entry,
    thermostat,
    tick,
    where,
)

ANNA = "person.anna"


async def start(hass, **entry):
    """A comfortable room with nothing waiting."""
    set_sensors(hass, temperature=23.5, humidity=65)
    entry = await setup_entry(hass, make_entry(**entry))
    await hass.async_block_till_done()
    return only(entry)


async def temperature(hass, value) -> None:
    hass.states.async_set(TEMP, str(value), {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()


async def humidity(hass, value) -> None:
    hass.states.async_set(HUMIDITY, str(value), {"unit_of_measurement": "%"})
    await hass.async_block_till_done()


async def test_a_settled_room_runs_no_checks(hass, fake_ac, freezer):
    room = await start(hass)
    # The one check due: the end of the hour after the fake AC was seen cooling.
    assert room.next_check == dt_util.utcnow() + timedelta(hours=1)
    await tick(hass, freezer, 60)
    checks = room.checks
    assert room.next_check is None
    await tick(hass, freezer, 60)
    assert room.checks == checks


async def test_a_sensors_jitter_starts_no_check(hass, fake_ac):
    room = await start(hass)
    checks = room.checks
    await temperature(hass, 23.52)
    await humidity(hass, 65.4)
    assert room.checks == checks


async def test_a_real_sensor_change_starts_a_check(hass, fake_ac):
    room = await start(hass)
    checks = room.checks
    await temperature(hass, 23.6)
    assert room.checks == checks + 1
    await humidity(hass, 66)
    assert room.checks == checks + 2


async def test_slow_drift_adds_up_to_a_check(hass, fake_ac):
    room = await start(hass)
    checks = room.checks
    for value in (23.54, 23.58):
        await temperature(hass, value)
    assert room.checks == checks
    await temperature(hass, 23.62)  # 0.12 from the reading the last check used
    assert room.checks == checks + 1
    assert room.room_temperature == 23.62


async def test_a_sensor_that_stops_reading_starts_a_check(hass, fake_ac):
    room = await start(hass)
    await temperature(hass, "unavailable")
    assert room.feels_like is None
    await temperature(hass, 23.5)
    assert room.feels_like is not None


async def test_the_fan_doesnt_move_the_feels_like_people_see(hass, fake_ac):
    """A target change that speeds the fan up leaves the number where it was."""
    room = await start(hass)
    await set_target(hass, 20)  # well off the target, so the fan goes to its highest
    assert fake_ac.fan_mode == "high"
    await temperature(hass, 23.7)  # a check that sees the fan on high
    on_lowest = comfort.feels_like(23.7, 65, 0.1, 0.7, 1.1, 0.0)
    assert room.feels_like == on_lowest
    assert thermostat(hass).attributes["current_temperature"] == round(on_lowest, 1)
    feels = hass.states.get("sensor.living_room_local_warming_feels_like")
    assert float(feels.state) == round(on_lowest, 2)


async def test_changes_in_the_same_moment_share_one_check(hass, fake_ac):
    room = await start(hass)
    checks = room.checks
    set_sensors(hass, temperature=23.7, humidity=67)  # still comfortable: nothing sent
    await hass.async_block_till_done()
    assert room.checks == checks + 1


async def test_the_next_check_is_set_for_when_something_is_due(hass, fake_ac, freezer):
    room = await start(hass)
    await temperature(hass, 25)  # warm, so the AC is cooling
    await tick(hass, freezer, 1)
    await temperature(hass, 21)  # too cool while cooling: off, heats after the wait
    assert room.next_check == dt_util.utcnow() + timedelta(minutes=5)
    assert fake_ac.hvac_mode == "off"
    checks = room.checks
    await tick(hass, freezer, 4)
    assert room.checks == checks
    await tick(hass, freezer, 1)
    assert room.checks == checks + 2  # the due check, and one for the AC's reply
    assert fake_ac.hvac_mode == "heat"


async def test_everyone_leaving_sets_the_check_for_when_away_is_due(
    hass, fake_ac, freezer
):
    where(hass, anna="home")
    room = await start(hass, data={"people": [ANNA]})
    await tick(hass, freezer, 1)
    where(hass, anna="not_home")
    await hass.async_block_till_done()
    assert room.next_check == dt_util.utcnow() + timedelta(minutes=5)
    await tick(hass, freezer, 5)
    assert room.away
    assert room.next_check is None  # nothing happens until someone's home


async def test_a_change_on_the_ac_is_found_without_seeing_it_happen(
    hass, fake_ac: FakeAc, freezer
):
    """A missed update: the next check still finds the AC isn't as it was left."""
    room = await start(hass)
    freezer.tick(timedelta(seconds=31))
    with patch.object(RoomRunner, "schedule_check"):
        fake_ac.remote(target_temperature=21)
        await hass.async_block_till_done()
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 24
    await room.async_check("test")
    assert room.target == 21


async def test_the_ac_turned_on_while_nobody_looked_is_found(hass, fake_ac, freezer):
    room = await start(hass)
    await set_mode(hass, "off")
    freezer.tick(timedelta(seconds=31))
    with patch.object(RoomRunner, "schedule_check"):
        fake_ac.remote(hvac_mode="heat")
        await hass.async_block_till_done()
    await room.async_check("test")
    assert room.mode == "heat"  # someone turned it on: their mode is kept
    assert fake_ac.hvac_mode == "heat"


async def test_a_check_with_nothing_changed_sends_nothing(hass, fake_ac, freezer):
    room = await start(hass)
    await set_target(hass, 22)
    await tick(hass, freezer, 30)
    fake_ac.calls.clear()
    for _ in range(3):
        await room.async_check("test")
    assert fake_ac.calls == []


async def test_the_ac_cooling_until_just_now_still_counts_as_cooling(
    hass, fake_ac, freezer
):
    """The wait before heating counts from when cooling was last seen."""
    room = await start(hass)
    await temperature(hass, 25)  # warm, so the AC is cooling
    await tick(hass, freezer, 20)
    fake_ac.remote(hvac_mode="off")
    await hass.async_block_till_done()
    assert room.last_seen["last_cooling"] == dt_util.utcnow()


async def test_the_snapshot_holds_what_the_check_saw(hass, fake_ac):
    room = await start(hass)
    seen = room.snapshot
    assert seen.temperatures == {TEMP: 23.5}
    assert seen.humidities == {HUMIDITY: 65}
    assert seen.ac.entity_id == AC
    assert seen.room_temperature == 23.5
    assert seen.feels_like == room.feels_like  # in still air
