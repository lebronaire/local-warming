"""What the panel shows for a room."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.local_warming.const import DEFAULTS
from custom_components.local_warming.controller import ComfortableRange, Decision
from custom_components.local_warming.status import (
    room_card,
    room_events,
    room_status,
)

NOW = dt_util.utcnow()


def record(change, *, mode="auto", fan="auto", direct=False, source="user", time="t"):
    return {
        "time": time,
        "change": change,
        "direct": direct,
        "source": source,
        "target_after": 22.0,
        "mode": mode,
        "fan_mode": fan,
    }


def room(**changes):
    """A room as status reads it: comfortable in Auto, AC cooling on low."""
    values = {
        "room_id": "r1",
        "name": "Lounge Room",
        "ac_state": State("climate.ac", "cool", {"temperature": 24, "fan_mode": "low"}),
        "ac_available": True,
        "decision": Decision(),
        "settings": dict(DEFAULTS),
        "mode": "auto",
        "fan_mode": "auto",
        "manual": False,
        "away": False,
        "away_at": None,
        "no_reading": False,
        "in_control": True,
        "feels_like": 22.1,
        "comfortable": ComfortableRange(None, heat_under=0.5, cool_over=0.5, near=0.5),
        "room_temperature": 22.4,
        "target": 22.0,
        "humidity": 59.0,
        "shift": 0.1,
        "house": SimpleNamespace(running_average=24.0),
        "fan_mapping": {"low": "low", "hi": "high"},
        "history": SimpleNamespace(records=[]),
        "ac_id": "climate.ac",
        "safety_stop_at": None,
    }
    return SimpleNamespace(**(values | changes))


def status(hass, **changes):
    return room_status(hass, room(**changes))


async def test_a_comfortable_room_says_what_the_ac_is_doing(hass: HomeAssistant):
    result = status(hass)
    assert result["state"] == "cool"
    assert result["status"] == "Cooling"
    assert result["feels_like"] == "22.1°"
    assert result["room_temperature"] == "22.4°"
    assert result["target"] == "22°"
    assert result["humidity"] == "59%"
    assert result["weather"] == {"average": "24°", "effect": "Feels 0.1° cooler"}
    assert result["ac"] == {
        "available": True,
        "mode": "cool",
        "mode_name": "Cool",
        "setpoint": "24°",
        "fan": "Low",
    }
    assert result["manual"] == []


async def test_auto_with_the_ac_resting_is_idle(hass):
    result = status(hass, ac_state=State("climate.ac", "off", {}))
    assert (result["state"], result["status"]) == ("idle", "Idle")


async def test_a_room_in_fahrenheit(hass):
    hass.config.units = US_CUSTOMARY_SYSTEM
    result = status(hass)
    assert result["target"] == "71.6°"
    assert result["weather"] == {"average": "75.2°", "effect": "Feels 0.2° cooler"}


async def test_the_range_bar_centres_on_the_target(hass):
    # 8° across: 0.5° either side of 22° is 43.8% to 56.2%; 22.1° is at 51.25%.
    assert status(hass)["scale"] == {"feels_like": 51.3, "from": 43.8, "to": 56.2}
    assert status(hass, feels_like=40)["scale"]["feels_like"] == 100
    # Without feels-like or a target there is nothing to decide, so no decision.
    assert status(hass, comfortable=None, decision=None)["scale"] is None
    assert status(hass, target=None, decision=None)["scale"] is None


@pytest.mark.parametrize(
    ("changes", "state", "label"),
    [
        ({"ac_available": False, "ac_state": None}, "offline", "Offline"),
        ({"mode": "off", "manual": True}, "off", "Off"),
        ({"mode": "cool", "manual": True}, "manual", "Manual"),
        ({"mode": "cool", "manual": True, "away": True}, "away", "Away"),
        ({"in_control": False, "away": True}, "normal_ac", "Disabled"),
        (
            {"in_control": False, "ac_available": False, "ac_state": None},
            "normal_ac",
            "Disabled",
        ),
        # Waiting to switch: what's coming, not the mode the AC is still in.
        (
            {"decision": Decision(waiting_for="heat", switch_at=NOW)},
            "heat_soon",
            "Heating soon",
        ),
        (
            {
                "decision": Decision(waiting_for="cool", switch_at=NOW),
                "ac_state": State("climate.ac", "heat", {}),
            },
            "cool_soon",
            "Cooling soon",
        ),
        (
            {
                "decision": Decision(waiting_for="heat", switch_at=NOW),
                "mode": "auto",
                "manual": True,  # a fan speed someone is holding
            },
            "manual",
            "Manual",
        ),
        (
            {
                "decision": None,
                "ac_state": State("climate.ac", "dry", {}),
            },
            "idle",
            "Idle",
        ),
    ],
)
async def test_the_label_on_a_rooms_card(hass, changes, state, label):
    result = status(hass, **changes)
    assert (result["state"], result["status"]) == (state, label)


async def test_an_away_room_shows_who_turned_the_ac_off(hass):
    result = status(
        hass,
        away=True,
        decision=None,
        history=SimpleNamespace(records=[record("away", source="local_warming")]),
    )
    assert result["recent"][0]["text"] == "AC off because everyone's away"
    assert result["recent"][0]["by"] == "By Local Warming"


async def test_an_ac_that_is_gone(hass):
    result = status(hass, ac_available=False, ac_state=None, decision=None)
    assert result["ac"] == {
        "available": False,
        "mode": None,
        "mode_name": None,
        "setpoint": None,
        "fan": None,
    }


async def test_fan_speeds_go_by_their_local_warming_names(hass):
    def fan(speed):
        ac = State("climate.ac", "cool", {"fan_mode": speed})
        return status(hass, ac_state=ac)["ac"]["fan"]

    assert fan("hi") == "High"
    assert fan("auto") == "Auto"
    assert fan("Powerful") == "Powerful"  # not matched to a Local Warming speed


async def test_the_wait_between_heating_and_cooling_says_when_it_ends(hass):
    """The panel counts down to it, in place of {time}."""
    until = NOW + timedelta(minutes=4)
    decision = Decision(waiting_for="heat", switch_at=until)
    shown = status(hass, decision=decision)
    assert shown["waiting"] == {
        "text": "Heating starts in {time}. Going straight from cooling to heating can damage the AC.",
        "until": until.isoformat(),
    }
    cooling = Decision(waiting_for="cool", switch_at=until)
    assert status(hass, decision=cooling)["waiting"]["text"] == (
        "Cooling starts in {time}. Going straight from heating to cooling can damage the AC."
    )
    assert status(hass)["waiting"] is None
    assert status(hass, decision=None)["waiting"] is None


async def test_a_room_about_to_go_away_says_when(hass):
    """The card counts down to it, in place of {time}."""
    until = NOW + timedelta(minutes=4)
    assert status(hass, away_at=until)["away_soon"] == {
        "text": "Away in {time}",
        "until": until.isoformat(),
    }
    assert status(hass)["away_soon"] is None
    assert "away_soon" in room_card(hass, room(away_at=until))


async def test_manual_changes_say_what_changed_from_and_to(hass):
    records = [
        record("target", time="1"),
        record("mode", mode="cool", direct=True, time="2"),
        record("mode", mode="heat", time="3"),
        record("fan", mode="heat", fan="hi", time="4"),
    ]
    result = status(
        hass,
        mode="heat",
        fan_mode="hi",
        manual=True,
        history=SimpleNamespace(records=records),
    )
    assert result["manual"] == [
        {"what": "Mode", "from": "Cool", "to": "Heat", "time": "3"},
        {"what": "Fan", "from": "Auto", "to": "High", "time": "4"},
    ]


async def test_a_manual_change_with_nothing_before_it_was_from_auto(hass):
    result = status(
        hass,
        mode="off",
        history=SimpleNamespace(records=[record("mode", mode="off", time="1")]),
    )
    assert result["manual"] == [
        {"what": "Mode", "from": "Auto", "to": "Off", "time": "1"}
    ]


async def test_a_manual_change_no_longer_in_the_history(hass):
    assert status(hass, mode="cool")["manual"] == [
        {"what": "Mode", "from": "Auto", "to": "Cool", "time": None}
    ]


async def test_recent_changes_say_who_made_them(hass):
    records = [
        record("target", source="automation", time="1"),
        record("fan", fan="low", direct=True, time="2"),
        record("resume", time="3"),
    ]
    result = status(hass, history=SimpleNamespace(records=records))
    assert result["recent"] == [
        {"time": "3", "text": "Resumed", "by": "In Home Assistant", "icon": "account"},
        {"time": "2", "text": "Fan set to low", "by": "On the AC", "icon": "remote"},
        {
            "time": "1",
            "text": "Set to feel like 22°",
            "by": "By an automation",
            "icon": "robot-outline",
        },
    ]


async def test_events_name_the_automation_and_mark_local_warmings_own(hass):
    records = [
        record("target", source="automation", time="1")
        | {"automation": "Kids bedtime"},
        record("away", source="local_warming", time="2"),
    ]
    recent = status(hass, history=SimpleNamespace(records=records))["recent"]
    assert [(item["by"], item["icon"]) for item in recent] == [
        ("By Local Warming", "fire"),
        ("Automation: Kids bedtime", "robot-outline"),
    ]


async def test_a_change_by_a_known_person_shows_who(hass):
    hass.states.async_set(
        "person.anna",
        "home",
        {"friendly_name": "Anna", "user_id": "u1", "entity_picture": "/api/image/a"},
    )
    hass.states.async_set("person.ben", "home", {"user_id": "u2"})
    records = [
        record("target", time="1") | {"user_id": "u1"},
        record("target", time="2") | {"user_id": "u2"},  # no picture set
        record("target", time="3") | {"user_id": "someone-else"},
    ]
    recent = status(hass, history=SimpleNamespace(records=records))["recent"]
    assert [(item.get("who"), item.get("picture")) for item in recent] == [
        (None, None),
        ("ben", None),
        ("Anna", "/api/image/a"),
    ]


async def test_a_room_with_local_warming_off_says_so(hass: HomeAssistant):
    result = status(hass, in_control=False, decision=None)
    assert result["in_control"] is False
    assert result["control_entity"] is None  # not registered in this test
    assert result["thermostat_entity"] is None
    assert result["scale"] is None  # no comfortable range to show


async def test_a_room_names_its_thermostat_so_the_card_can_change_the_target(hass):
    er.async_get(hass).async_get_or_create(
        "climate", "local_warming", "r1_thermostat", suggested_object_id="lounge_room"
    )
    assert status(hass)["thermostat_entity"] == "climate.lounge_room"


# --- The Log ---


def history(count):
    """count changes, a minute apart, oldest first."""
    return SimpleNamespace(
        records=[
            record("target", time=(NOW + timedelta(minutes=n)).isoformat())
            for n in range(count)
        ]
    )


async def test_events_page_back_through_the_whole_history(hass):
    a_room = room(history=history(120))
    first = room_events(hass, a_room)
    assert len(first["events"]) == 50
    assert first["events"][0]["time"] == (NOW + timedelta(minutes=119)).isoformat()
    assert first["more"]
    second = room_events(hass, a_room, before=first["events"][-1]["time"])
    assert second["events"][0]["time"] == (NOW + timedelta(minutes=69)).isoformat()
    assert second["more"]
    last = room_events(hass, a_room, before=second["events"][-1]["time"])
    assert len(last["events"]) == 20
    assert last["events"][-1]["time"] == NOW.isoformat()
    assert not last["more"]


async def test_events_say_the_same_as_the_recent_ones(hass):
    a_room = room(history=history(3))
    events = room_events(hass, a_room)["events"]
    assert [
        {k: v for k, v in event.items() if k != "details"} for event in events
    ] == room_status(hass, a_room)["recent"]


async def test_events_say_what_the_room_and_ac_were_doing_at_the_time(hass):
    change = record("target", mode="cool", fan="low") | {
        "target_before": 22.0,
        "target_after": 23.0,
        "outdoor_shift": 0.4,
        "room_temperature": 24.56,
        "humidity": 58.4,
        "feels_like": 24.31,
        "outdoor_temperature": 30.0,
        "outdoor_humidity": 40.2,
        "running_average": 24.06,
        "ac_mode": "cool",
        "ac_setpoint": 22.0,
        "ac_fan_speed": "hi",
    }
    a_room = room(history=SimpleNamespace(records=[change]))
    (event,) = room_events(hass, a_room)["events"]
    assert event["details"] == {
        "target": "22° → 23°",
        "feels_like": "24.3°",
        "room_temperature": "24.6°",
        "humidity": "58%",
        "outdoor": "30°",
        "outdoor_humidity": "40%",
        "running_average": "24.1°",
        "shift": "+0.4°",
        "mode": "Cool",
        "fan": "Low",
        "ac": "Cool, 22°, fan High",
    }


async def test_events_leave_out_what_was_not_known(hass):
    """No sensors or AC at the time, as in a room's first record; nothing changed."""
    a_room = room(history=SimpleNamespace(records=[record("resume")]))
    (event,) = room_events(hass, a_room)["events"]
    assert event["details"] == {
        "target": "22°",
        "feels_like": None,
        "room_temperature": None,
        "humidity": None,
        "outdoor": None,
        "outdoor_humidity": None,
        "running_average": None,
        "shift": None,
        "mode": "Auto",
        "fan": "Auto",
        "ac": None,
    }


async def test_a_stopped_room_says_so_and_how_to_start_again(hass: HomeAssistant):
    result = status(hass, safety_stop_at=NOW, decision=None)
    assert result["state"] == "stopped"
    assert result["status"] == "Stopped"


async def test_a_room_with_no_reading_says_so(hass: HomeAssistant):
    result = status(
        hass, no_reading=True, manual=True, feels_like=None, comfortable=None
    )
    assert result["state"] == "no_reading"
    assert result["status"] == "No reading"


async def test_away_shows_before_no_reading(hass: HomeAssistant):
    assert status(hass, no_reading=True, away=True)["state"] == "away"


async def test_an_offline_ac_shows_before_a_stop(hass: HomeAssistant):
    assert status(hass, safety_stop_at=NOW, ac_available=False)["state"] == "offline"


async def test_events_show_an_ac_that_reported_no_setpoint_or_fan(hass):
    change = record("away", source="local_warming") | {"ac_mode": "off"}
    a_room = room(history=SimpleNamespace(records=[change]))
    (event,) = room_events(hass, a_room)["events"]
    assert event["details"]["ac"] == "Off"


async def test_recent_weather_says_how_it_changes_how_the_room_feels(hass):
    # Weeks of cold weather: people are used to it, so a room feels warmer.
    cold = status(hass, shift=-0.84, house=SimpleNamespace(running_average=14.4))
    assert cold["weather"] == {"average": "14.4°", "effect": "Feels 0.8° warmer"}
    mild = status(hass, shift=0.02, house=SimpleNamespace(running_average=20.1))
    assert mild["weather"] == {"average": "20.1°", "effect": "No change"}


async def test_recent_weather_shows_only_when_it_counts(hass):
    off = status(hass, settings=dict(DEFAULTS) | {"outdoor_shift": False})
    assert off["weather"] is None
    unknown = status(hass, shift=0.0, house=SimpleNamespace(running_average=None))
    assert unknown["weather"] is None


async def test_a_room_describes_the_device_of_the_ac_it_runs(hass):
    """As Home Assistant's own Device info card does."""
    assert status(hass)["ac_device"] is None  # an AC with no device
    entry = MockConfigEntry(domain="esphome")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", "1")},
        name="SEZ",
        model="nanoc6-sez60da",
        manufacturer="home",
        sw_version="1.0.9 (ESPHome 2026.11.1)",
    )
    er.async_get(hass).async_get_or_create(
        "climate", "esphome", "1", suggested_object_id="ac", device_id=device.id
    )
    assert status(hass)["ac_device"] == {
        "id": device.id,
        "name": "SEZ",
        "model": "nanoc6-sez60da",
        "manufacturer": "home",
        "firmware": "1.0.9 (ESPHome 2026.11.1)",
        # Not loaded here, so known only by its domain.
        "integration": {"domain": "esphome", "name": "esphome"},
    }
    devices.async_update_device(device.id, name_by_user="Lounge AC")
    assert status(hass)["ac_device"]["name"] == "Lounge AC"


async def test_the_acs_integration_goes_by_its_name(hass):
    await async_setup_component(hass, "persistent_notification", {})
    entry = MockConfigEntry(domain="persistent_notification")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("persistent_notification", "1")}
    )
    er.async_get(hass).async_get_or_create(
        "climate",
        "persistent_notification",
        "1",
        suggested_object_id="ac",
        device_id=device.id,
    )
    shown = status(hass)["ac_device"]
    assert shown["integration"] == {
        "domain": "persistent_notification",
        "name": "Persistent Notification",
    }


# --- The card says why ---

FAR = ComfortableRange("just_cooled", heat_under=2.0, cool_over=0.5, near=0.5)
RESTING = State("climate.ac", "off", {"hvac_modes": ["off", "heat", "cool"]})


@pytest.mark.parametrize(
    ("changes", "line"),
    [
        ({"decision": Decision(reason="cooling")}, "Cooling until it feels like 22°."),
        (
            {"decision": Decision(reason="idle"), "ac_state": RESTING},
            "Cooling starts at 22.5°, heating at 20°.",
        ),
        (
            {"decision": Decision(reason="just_cooled"), "ac_state": RESTING},
            "Just cooled. Heating starts at 20°.",
        ),
        (  # an AC that can't heat
            {
                "decision": Decision(reason="just_cooled"),
                "ac_state": State("climate.ac", "off", {"hvac_modes": ["cool"]}),
            },
            "Cooling starts at 22.5°.",
        ),
        # Any other status says why by itself.
        ({"decision": Decision(reason="cooling"), "away": True}, None),
        ({"decision": Decision(reason="just_cooled")}, None),  # the AC still cooling
        (
            {"decision": Decision(reason="cooling", waiting_for="heat", switch_at=NOW)},
            None,
        ),
        ({"decision": Decision()}, None),
        ({"decision": None}, None),
    ],
)
async def test_a_room_in_auto_says_why(hass, changes, line):
    assert status(hass, comfortable=FAR, **changes)["reason"] == line


async def test_the_reason_is_in_the_houses_units(hass):
    hass.config.units = US_CUSTOMARY_SYSTEM
    result = status(
        hass,
        comfortable=FAR,
        decision=Decision(reason="just_cooled"),
        ac_state=RESTING,
    )
    assert result["reason"] == "Just cooled. Heating starts at 68°."


async def test_the_range_bar_is_wider_on_a_side_at_the_far_side(hass):
    # 8° across: from 2° under 22° to 0.5° over it is 25% to 56.2%.
    scale = status(hass, comfortable=FAR)["scale"]
    assert (scale["from"], scale["to"]) == (25, 56.2)
