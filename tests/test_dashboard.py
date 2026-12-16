"""What a dashboard card needs to show a room like the panel's room card."""

import json
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant

from custom_components.local_warming import words

from .conftest import (
    OUTDOOR,
    RESUME,
    STATUS,
    SWITCH_NOW,
    make_entry,
    only,
    press,
    set_fan,
    set_mode,
    set_outdoor,
    set_sensors,
    set_target,
    setup_entry,
    thermostat,
    turn,
    use_fahrenheit,
)

COMPONENT = Path(__file__).parent.parent / "custom_components" / "local_warming"


@pytest.fixture
async def waiting(hass: HomeAssistant, fake_ac):
    """A room that was cooling when a new target needs heating: the AC goes off and
    it waits, to protect the AC."""
    set_sensors(hass, temperature=22, humidity=50)
    set_outdoor(hass, 30)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    await set_target(hass, 28)
    assert fake_ac.hvac_mode == "off"
    assert only(entry).decision.waiting_for == "heat"
    return entry


# --- Status ---


async def test_status_says_how_the_room_is_doing(hass, room):
    state = hass.states.get(STATUS)
    assert state.state == "idle"
    assert state.attributes["options"] == list(words.STATUS)
    # Target 24. The AC was cooling, so for an hour heating starts only at 2 under.
    assert state.attributes["comfortable_from"] == 22
    assert state.attributes["comfortable_to"] == 24.5
    assert state.attributes["waiting_until"] is None


async def test_status_follows_people_s_changes(hass, room):
    await set_fan(hass, "high")
    assert hass.states.get(STATUS).state == "manual"
    await set_mode(hass, "off")
    assert hass.states.get(STATUS).state == "off"


async def test_status_with_local_warming_off_has_no_comfortable_range(hass, room):
    await turn(hass, False)
    state = hass.states.get(STATUS)
    assert state.state == "normal_ac"
    assert state.attributes["comfortable_from"] is None
    assert state.attributes["comfortable_to"] is None


async def test_comfortable_range_in_the_house_s_own_units(hass, fake_ac):
    use_fahrenheit(hass, fake_ac)
    await setup_entry(hass, make_entry())  # target 75 °F, from the AC
    state = hass.states.get(STATUS)
    # 0.5 °C over, and 2 °C under: the AC was cooling.
    assert state.attributes["comfortable_from"] == 71.4
    assert state.attributes["comfortable_to"] == 75.9


async def test_status_says_when_the_wait_ends(hass, waiting):
    room = only(waiting)
    assert hass.states.get(STATUS).state == "heat_soon"
    until = hass.states.get(STATUS).attributes["waiting_until"]
    assert until == room.decision.switch_at.isoformat()


def test_status_names_match_the_panel_s():
    strings = json.loads((COMPONENT / "strings.json").read_text())
    english = json.loads((COMPONENT / "translations" / "en.json").read_text())
    assert strings == english  # the same file twice: Home Assistant reads both
    for translations in (strings, english):
        states = translations["entity"]["sensor"]["status"]["state"]
        assert states == words.STATUS


# --- Resume ---


async def test_resume_hands_the_room_back(hass, room):
    await set_mode(hass, "cool")
    await set_fan(hass, "high")
    await press(hass, RESUME)
    assert thermostat(hass).state == "auto"
    assert thermostat(hass).attributes["fan_mode"] == "auto"
    assert only(room).history.records[-1]["change"] == "resume"


async def test_resume_with_nothing_to_resume_does_nothing(hass, room):
    before = len(only(room).history.records)
    await press(hass, RESUME)
    assert len(only(room).history.records) == before


# --- Switch now ---


async def test_switch_now_skips_the_wait(hass, waiting, fake_ac):
    await press(hass, SWITCH_NOW)
    assert fake_ac.hvac_mode == "heat"
    assert only(waiting).history.records[-1]["change"] == "switch_now"
    assert hass.states.get(STATUS).attributes["waiting_until"] is None


async def test_switch_now_is_kept_through_a_restart(hass, waiting, fake_ac):
    """Asked for while the AC wasn't answering: after a restart the wait stays skipped."""
    fake_ac.fail = True
    await press(hass, SWITCH_NOW)
    assert fake_ac.hvac_mode == "off"
    fake_ac.fail = False
    await hass.config_entries.async_reload(waiting.entry_id)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "heat"
    assert only(waiting).decision.waiting_for is None


async def test_switch_now_with_no_wait_does_nothing(hass, room):
    before = len(only(room).history.records)
    await press(hass, SWITCH_NOW)
    assert len(only(room).history.records) == before
