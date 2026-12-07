"""A room with no temperature reading for 10 minutes turns its AC off, until one is back."""

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.local_warming.const import EVENT_CHANGE

from .conftest import (
    STATUS,
    FakeAc,
    make_entry,
    only,
    set_mode,
    set_sensors,
    setup_entry,
    tick,
    turn,
)


async def start(hass: HomeAssistant):
    set_sensors(hass, temperature=25, humidity=65)  # warm, so the AC is cooling
    entry = await setup_entry(hass, make_entry())
    await hass.async_block_till_done()
    return entry


async def lose_the_reading(hass: HomeAssistant) -> None:
    set_sensors(hass, temperature="unavailable", humidity=65)
    await hass.async_block_till_done()


def mode_changes(fake_ac: FakeAc) -> list:
    return [value for name, value in fake_ac.calls if name == "mode"]


async def test_ac_goes_off_after_ten_minutes_without_a_reading(
    hass, fake_ac: FakeAc, freezer
):
    entry = await start(hass)
    assert fake_ac.hvac_mode == "cool"
    events = async_capture_events(hass, EVENT_CHANGE)
    await lose_the_reading(hass)
    await tick(hass, freezer, 9)
    assert fake_ac.hvac_mode == "cool"  # left as it is
    assert hass.states.get(STATUS).state == "cool"
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"
    assert hass.states.get(STATUS).state == "no_reading"
    assert only(entry).mode == "auto"  # still Local Warming's room
    (event,) = events
    assert event.data["change"] == "no_reading"
    assert event.data["source"] == "local_warming"
    fake_ac.calls.clear()
    await tick(hass, freezer, 30)
    assert fake_ac.calls == []
    assert len(events) == 1


async def test_the_room_carries_on_when_a_reading_is_back(hass, fake_ac, freezer):
    await start(hass)
    await lose_the_reading(hass)
    await tick(hass, freezer, 10)
    assert fake_ac.hvac_mode == "off"
    set_sensors(hass, temperature=25, humidity=65)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "cool"
    assert hass.states.get(STATUS).state == "cool"


async def test_a_short_gap_in_readings_changes_nothing(hass, fake_ac, freezer):
    await start(hass)
    fake_ac.calls.clear()
    await lose_the_reading(hass)
    await tick(hass, freezer, 9)
    set_sensors(hass, temperature=25, humidity=65)
    await tick(hass, freezer, 30)
    assert mode_changes(fake_ac) == []
    await lose_the_reading(hass)
    await tick(hass, freezer, 9)
    assert mode_changes(fake_ac) == []  # the ten minutes start again each time


async def test_a_mode_someone_chose_goes_off_too_and_comes_back(hass, fake_ac, freezer):
    entry = await start(hass)
    await set_mode(hass, "cool")
    await lose_the_reading(hass)
    await tick(hass, freezer, 10)
    assert fake_ac.hvac_mode == "off"
    assert only(entry).mode == "cool"  # their choice is kept
    assert hass.states.get(STATUS).state == "no_reading"
    set_sensors(hass, temperature=25, humidity=65)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "cool"


async def test_an_ac_turned_on_with_no_reading_goes_off_again(hass, fake_ac, freezer):
    await start(hass)
    await lose_the_reading(hass)
    await tick(hass, freezer, 10)
    fake_ac.remote(hvac_mode="cool")
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"


async def test_a_room_that_is_off_says_off(hass, fake_ac, freezer):
    await start(hass)
    await set_mode(hass, "off")
    events = async_capture_events(hass, EVENT_CHANGE)
    await lose_the_reading(hass)
    await tick(hass, freezer, 10)
    assert hass.states.get(STATUS).state == "off"
    assert events == []


async def test_local_warming_off_for_the_room_leaves_the_ac_alone(
    hass, fake_ac, freezer
):
    await start(hass)
    await turn(hass, False)
    await lose_the_reading(hass)
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "cool"
    assert hass.states.get(STATUS).state == "normal_ac"


async def test_the_ten_minutes_start_again_after_a_restart(hass, fake_ac, freezer):
    entry = await start(hass)
    await lose_the_reading(hass)
    await tick(hass, freezer, 6)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await tick(hass, freezer, 6)
    assert fake_ac.hvac_mode == "cool"
    await tick(hass, freezer, 4)
    assert fake_ac.hvac_mode == "off"


async def test_an_off_the_ac_did_not_take_is_tried_again(hass, fake_ac, freezer):
    await start(hass)
    events = async_capture_events(hass, EVENT_CHANGE)
    await lose_the_reading(hass)
    fake_ac.fail = True
    await tick(hass, freezer, 10)
    assert fake_ac.hvac_mode == "cool"
    assert events == []  # nothing to record until the AC is off
    fake_ac.fail = False
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"
    assert len(events) == 1
