"""Rooms turn off when all their people are away, and back to Auto when one gets home."""

from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.local_warming.const import EVENT_CHANGE

from .conftest import (
    AC,
    FakeAc,
    make_entry,
    only,
    room_data,
    set_fan,
    set_mode,
    set_sensors,
    set_target,
    setup_entry,
    thermostat,
    tick,
    turn,
    where,
)

ANNA = "person.anna"
BEN = "person.ben"


async def start(hass: HomeAssistant, entry=None):
    set_sensors(hass, temperature=25, humidity=65)  # warm, so the AC is cooling
    where(hass, anna="home", ben="home")
    entry = await setup_entry(
        hass, entry or make_entry(rooms=[room_data(people=[ANNA, BEN])])
    )
    await hass.async_block_till_done()
    return entry


async def everyone_leaves(hass, freezer):
    where(hass, anna="not_home", ben="Work")  # a zone away from home counts as away
    await hass.async_block_till_done()
    await tick(hass, freezer, 5)


async def test_ac_goes_off_once_everyone_has_been_away_a_while(
    hass, fake_ac: FakeAc, freezer
):
    entry = await start(hass)
    events = async_capture_events(hass, EVENT_CHANGE)
    where(hass, anna="not_home")
    await tick(hass, freezer, 10)
    assert fake_ac.hvac_mode == "cool"  # Ben is still home
    where(hass, ben="not_home")
    await tick(hass, freezer, 4)
    assert fake_ac.hvac_mode == "cool"  # not away long enough yet
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"
    state = thermostat(hass)
    assert state.state == "auto"  # Local Warming is still in charge
    assert state.attributes["hvac_action"] == "off"
    assert only(entry).away
    (event,) = events
    assert event.data["change"] == "away"
    assert event.data["source"] == "local_warming"
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "off"  # stays off while everyone's away


async def test_someone_coming_home_sets_the_room_back_to_auto(
    hass, fake_ac: FakeAc, freezer
):
    entry = await start(hass)
    await set_mode(hass, "cool")  # a mode someone chose before leaving
    await everyone_leaves(hass, freezer)
    events = async_capture_events(hass, EVENT_CHANGE)
    set_sensors(hass, temperature=25, humidity=65)  # warm, so it cools again
    where(hass, ben="home")
    await hass.async_block_till_done()
    room = only(entry)
    assert not room.away
    assert room.mode == "auto"
    assert room.fan_mode == "auto"
    assert fake_ac.hvac_mode == "cool"  # Auto turns the AC on in a mode at once
    (event,) = events
    assert event.data["change"] == "home"


async def test_the_house_people_count_for_rooms_without_their_own(
    hass, fake_ac: FakeAc, freezer
):
    await start(hass, make_entry(data={"people": [ANNA]}))
    where(hass, anna="not_home")
    await tick(hass, freezer, 5)
    assert fake_ac.hvac_mode == "off"


async def test_a_room_with_nobody_picked_never_goes_off(hass, fake_ac, freezer):
    await start(hass, make_entry(data={"people": [ANNA]}, rooms=[room_data(people=[])]))
    where(hass, anna="not_home")
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "cool"


@pytest.mark.parametrize("unclear", ["unknown", "unavailable", None])
async def test_someone_whose_whereabouts_are_unclear_counts_as_home(
    hass, fake_ac, freezer, unclear
):
    await start(hass)
    where(hass, anna="not_home")
    if unclear is None:
        hass.states.async_remove(BEN)
    else:
        where(hass, ben=unclear)
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "cool"


async def test_a_mode_picked_on_the_thermostat_while_away_stands(
    hass, fake_ac, freezer
):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await tick(hass, freezer, 1)
    await set_mode(hass, "cool")  # someone turns it on from their phone
    room = only(entry)
    assert not room.away
    assert room.mode == "cool"
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "cool"  # not turned off again
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert room.mode == "cool"  # not set back to Auto either
    await everyone_leaves(hass, freezer)
    assert fake_ac.hvac_mode == "off"  # the next time everyone leaves, it goes off


async def test_a_change_seen_on_the_ac_while_away_is_nobodys(hass, fake_ac, freezer):
    """Nobody is home to press the remote, so the AC changed by itself."""
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await tick(hass, freezer, 1)
    events = async_capture_events(hass, EVENT_CHANGE)
    fake_ac.remote(hvac_mode="cool", target_temperature=20, fan_mode="high")
    await tick(hass, freezer, 1)
    room = only(entry)
    assert room.away
    assert room.mode == "auto"
    assert room.fan_mode == "auto"
    assert room.target == 24
    assert fake_ac.hvac_mode == "off"  # turned off again
    assert events == []
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert room.target == 24  # what the AC showed never became the target


async def test_the_ac_changing_by_itself_in_a_room_turned_on_from_afar_is_put_back(
    hass, fake_ac, freezer
):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_mode(hass, "cool")
    await tick(hass, freezer, 1)
    fake_ac.remote(hvac_mode="off")
    await tick(hass, freezer, 1)
    assert only(entry).mode == "cool"
    assert fake_ac.hvac_mode == "cool"


async def test_a_change_on_the_ac_just_after_everyone_left_is_a_persons(
    hass, fake_ac, freezer
):
    """Someone turning the AC off on their way out, before the wait is over."""
    entry = await start(hass)
    where(hass, anna="not_home", ben="not_home")
    await tick(hass, freezer, 1)
    fake_ac.remote(hvac_mode="off")
    await tick(hass, freezer, 1)
    assert only(entry).mode == "off"


async def test_a_target_change_while_away_turns_the_room_back_on(
    hass, fake_ac, freezer
):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_target(hass, 22)
    assert not only(entry).away
    assert fake_ac.hvac_mode == "cool"


async def test_a_room_turned_off_while_away_stays_off_on_return(hass, fake_ac, freezer):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_mode(hass, "off")
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert only(entry).mode == "off"
    assert fake_ac.hvac_mode == "off"


async def test_a_room_already_off_stays_off(hass, fake_ac, freezer):
    entry = await start(hass)
    await set_mode(hass, "off")
    events = async_capture_events(hass, EVENT_CHANGE)
    await everyone_leaves(hass, freezer)
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert only(entry).mode == "off"
    assert events == []


async def test_away_lasts_through_a_restart(hass, fake_ac, freezer):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await tick(hass, freezer, 10)
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert only(entry).mode == "auto"
    assert fake_ac.hvac_mode == "cool"


async def test_away_waits_for_the_ac(hass, fake_ac, freezer):
    """Unavailable AC: nothing to turn off, so it goes off once it's back."""
    await start(hass)
    hass.states.async_set(AC, "unavailable")
    await everyone_leaves(hass, freezer)
    fake_ac.async_write_ha_state()
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"


# --- Decided afresh ---


async def resume(entry) -> None:
    await only(entry).async_resume(None)


async def test_resume_while_everyone_is_away_goes_straight_to_away(
    hass, fake_ac, freezer
):
    """A room that was off when everyone left, then Resume kept it cooling all day."""
    entry = await start(hass)
    await set_mode(hass, "off")
    await everyone_leaves(hass, freezer)
    await resume(entry)
    await hass.async_block_till_done()
    room = only(entry)
    assert room.away
    assert room.mode == "auto"
    assert fake_ac.hvac_mode == "off"
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "off"
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "cool"


async def test_auto_while_everyone_is_away_goes_straight_to_away(
    hass, fake_ac, freezer
):
    """Auto on the thermostat hands the room back, the same as Resume."""
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_mode(hass, "cool")  # someone turns it on from afar
    assert fake_ac.hvac_mode == "cool"
    await set_mode(hass, "auto")
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_resume_after_a_change_while_away_goes_away(hass, fake_ac, freezer):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_target(hass, 22)  # someone cooling the room ahead of getting home
    assert fake_ac.hvac_mode == "cool"
    await resume(entry)
    await hass.async_block_till_done()
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_local_warming_back_on_while_everyone_is_away_goes_away(
    hass, fake_ac, freezer
):
    entry = await start(hass)
    await turn(hass, False)
    await everyone_leaves(hass, freezer)
    assert fake_ac.hvac_mode == "cool"  # Local Warming leaves the AC alone while off
    await turn(hass, True)
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_away_tries_again_when_the_ac_did_not_turn_off(hass, fake_ac, freezer):
    entry = await start(hass)
    fake_ac.fail = True
    await everyone_leaves(hass, freezer)
    assert fake_ac.hvac_mode == "cool"
    fake_ac.fail = False
    fake_ac.calls.clear()
    await tick(hass, freezer, 59 / 60)
    assert fake_ac.calls == []  # tried again after a minute, not before
    await tick(hass, freezer, 1 / 60)
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_away_tries_again_when_the_ac_comes_back_on_by_itself(
    hass, fake_ac, freezer
):
    """An AC restoring its last state after a power cut reports without a person."""
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    hass.states.async_set(AC, "unavailable")
    await tick(hass, freezer, 1)
    fake_ac.remote(hvac_mode="cool")  # back with its own defaults
    await tick(hass, freezer, 1)
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_a_fan_speed_picked_while_away_keeps_the_room_away(
    hass, fake_ac, freezer
):
    entry = await start(hass)
    await everyone_leaves(hass, freezer)
    await set_fan(hass, "high")
    await tick(hass, freezer, 1)
    assert only(entry).away
    assert fake_ac.hvac_mode == "off"


async def test_away_and_home_are_recorded_once_each(hass, fake_ac, freezer):
    entry = await start(hass)
    events = async_capture_events(hass, EVENT_CHANGE)
    await everyone_leaves(hass, freezer)
    await tick(hass, freezer, 30)
    assert [e.data["change"] for e in events] == ["away"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await tick(hass, freezer, 5)
    where(hass, anna="home")
    await tick(hass, freezer, 5)
    assert [e.data["change"] for e in events] == ["away", "home"]


async def test_a_room_says_when_it_goes_away(hass, fake_ac: FakeAc, freezer):
    """Its card counts down to it, so the wait doesn't look like a mistake."""
    entry = await start(hass)
    room = only(entry)
    assert room.away_at is None  # everyone's home
    where(hass, anna="not_home")
    await hass.async_block_till_done()
    assert room.away_at is None  # Ben is still home
    where(hass, ben="not_home")
    await hass.async_block_till_done()
    left = dt_util.utcnow()
    await tick(hass, freezer, 2)
    assert room.away_at == left + timedelta(minutes=5)
    await tick(hass, freezer, 3)
    assert room.away
    assert room.away_at is None  # it's Away now


async def test_someone_back_in_time_ends_the_countdown(hass, fake_ac, freezer):
    entry = await start(hass)
    where(hass, anna="not_home", ben="not_home")
    await tick(hass, freezer, 2)
    where(hass, ben="home")
    await hass.async_block_till_done()
    assert only(entry).away_at is None


async def test_a_room_that_wont_go_away_has_no_countdown(hass, fake_ac, freezer):
    entry = await start(hass)
    room = only(entry)
    await set_mode(hass, "off")
    where(hass, anna="not_home", ben="not_home")
    await tick(hass, freezer, 1)
    assert room.away_at is None  # a room that is Off stays Off
    await set_mode(hass, "cool")  # turned on from a phone, so it stands
    assert room.away_at is None
    where(hass, anna="home")
    await tick(hass, freezer, 1)
    where(hass, anna="not_home")
    await tick(hass, freezer, 1)
    assert room.away_at is not None  # everyone left again
    await turn(hass, False)
    assert room.away_at is None  # Local Warming is off for the room
