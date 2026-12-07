"""A room in a running Home Assistant: thermostat, sensors, control and people's changes."""

from datetime import timedelta

import pytest
from homeassistant.components.climate import (
    ATTR_FAN_MODE,
)
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.icon import async_get_icons
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.local_warming.const import DEFAULTS, DOMAIN, EVENT_CHANGE
from custom_components.local_warming.controller import OTHER_WAY

from .conftest import (
    OUTDOOR,
    STATUS,
    STRONG_FAN,
    TEMP,
    FakeAc,
    call,
    make_entry,
    only,
    room_data,
    set_fan,
    set_mode,
    set_outdoor,
    set_sensors,
    set_target,
    setup_entry,
    thermostat,
    tick,
    use_fahrenheit,
)


async def test_new_room_shows_feels_like_against_target_from_the_ac(
    hass: HomeAssistant, fake_ac: FakeAc
):
    set_sensors(hass, temperature=22, humidity=50)
    await setup_entry(hass, make_entry())
    state = thermostat(hass)
    assert state.state == "auto"
    assert state.attributes[ATTR_TEMPERATURE] == 24  # starts from the AC's setpoint
    # 2 °C too cool while cooling: past the target, so the AC goes off.
    assert fake_ac.calls == [("mode", "off")]
    assert state.attributes["current_temperature"] == 22
    assert state.attributes["current_humidity"] == 50
    assert state.attributes["fan_modes"] == ["auto", "low", "medium", "high"]
    assert state.attributes["hvac_modes"] == ["off", "auto", "heat", "cool", "fan_only"]
    assert (
        float(
            hass.states.get("sensor.living_room_local_warming_room_temperature").state
        )
        == 22
    )
    assert (
        float(
            hass.states.get("sensor.living_room_local_warming_outdoor_adjustment").state
        )
        == 0
    )


async def warm(hass: HomeAssistant) -> None:
    """The room warms past the band, so Auto has the AC cooling."""
    set_sensors(hass, temperature=25, humidity=65)
    await hass.async_block_till_done()


# --- Control ---


async def test_target_change_applies_at_once_and_is_recorded(hass, room, fake_ac):
    events = async_capture_events(hass, EVENT_CHANGE)
    await set_target(hass, 22)
    # This AC has no reading of its own, so: the target, less the 2 °C it's too warm.
    assert ("setpoint", 20) in fake_ac.calls
    assert ("fan", "high") in fake_ac.calls
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22
    (event,) = events
    assert event.data["change"] == "target"
    assert (event.data["target_before"], event.data["target_after"]) == (24, 22)
    assert event.data["source"] == "person"
    assert event.data["direct"] is False


async def test_change_by_an_automation_is_marked_as_such(hass, room):
    events = async_capture_events(hass, EVENT_CHANGE)
    await set_target(hass, 23, context=Context(parent_id="automation-run"))
    assert events[0].data["source"] == "automation"


async def test_a_change_keeps_which_user_made_it(hass, room, hass_admin_user):
    events = async_capture_events(hass, EVENT_CHANGE)
    await set_target(hass, 23, context=Context(user_id=hass_admin_user.id))
    # A change with nobody behind it: Local Warming's own record.
    only(room)._record("away", None, source="local_warming")
    assert [event.data["user_id"] for event in events] == [hass_admin_user.id, None]


async def test_a_change_by_an_automation_keeps_its_name(hass, room):
    """Found from the automation's own state, so one started by the clock counts too."""
    run = Context()  # no parent: nothing but the time set it off
    hass.states.async_set("automation.other", "on")  # not the one behind it
    hass.states.async_set(
        "automation.bedtime", "on", {"friendly_name": "Kids bedtime"}, context=run
    )
    events = async_capture_events(hass, EVENT_CHANGE)
    await set_target(hass, 23, context=run)
    assert events[0].data["source"] == "automation"
    assert events[0].data["automation"] == "Kids bedtime"


async def test_a_change_by_a_script_keeps_its_name(hass, room):
    run = Context()
    hass.states.async_set("script.cool_down", "on", context=run)
    events = async_capture_events(hass, EVENT_CHANGE)
    await set_target(hass, 23, context=run)
    assert events[0].data["automation"] == "cool down"


async def test_target_outside_the_limits_is_refused(hass, room):
    with pytest.raises(ServiceValidationError):
        await set_target(hass, 29)  # default highest target is 28


async def test_acts_at_once_outside_the_comfortable_range(hass, room, fake_ac):
    await warm(hass)
    # The target, less the 1.9 °C it feels too warm, on the AC's whole degrees.
    assert fake_ac.calls == [("mode", "cool"), ("setpoint", 22), ("fan", "high")]


async def test_off_turns_ac_off_and_stops_control(hass, room, fake_ac):
    await set_mode(hass, "off")
    assert fake_ac.hvac_mode == "off"
    assert thermostat(hass).state == "off"
    fake_ac.calls.clear()
    await set_target(hass, 20)
    assert fake_ac.calls == []


async def test_turning_on_from_off_starts_auto(hass, room, fake_ac):
    set_sensors(hass, temperature=25, humidity=65)
    await set_mode(hass, "off")
    await call(hass, "turn_on")
    assert thermostat(hass).state == "auto"
    assert fake_ac.hvac_mode == "cool"  # Auto picks a mode at once


async def test_forced_mode_applies_at_once(hass, room, fake_ac):
    await set_mode(hass, "heat")
    assert fake_ac.hvac_mode == "heat"
    assert thermostat(hass).state == "heat"


async def test_auto_hands_the_whole_room_back(hass, room, fake_ac):
    """Picking Auto is Resume: the fan goes back to Auto too."""
    await set_mode(hass, "heat")
    await set_fan(hass, "medium")
    await set_mode(hass, "auto")
    assert thermostat(hass).state == "auto"
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "auto"
    assert fake_ac.hvac_mode == "heat"  # a touch under the target: heats to it
    assert only(room).history.records[-1]["change"] == "resume"


async def test_picked_fan_speed_is_held_until_auto_or_target_change(
    hass, room, fake_ac, freezer
):
    await warm(hass)
    await set_fan(hass, "medium")
    assert fake_ac.fan_mode == "medium"
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "medium"
    set_sensors(hass, temperature=27, humidity=65)
    await tick(hass, freezer, 10)
    assert fake_ac.fan_mode == "medium"  # held, though far from the target
    await set_target(hass, 22)
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "auto"
    assert fake_ac.fan_mode == "high"


async def test_fan_auto_hands_the_fan_back(hass, room, fake_ac):
    await warm(hass)
    await set_fan(hass, "low")
    assert fake_ac.fan_mode == "low"
    await set_fan(hass, "auto")
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "auto"
    assert fake_ac.fan_mode == "high"  # well off the target: the highest


async def test_shows_what_the_ac_is_doing(hass, room):
    assert thermostat(hass).attributes["hvac_action"] == "cooling"


# --- Direct changes on the AC ---


async def remote(hass, freezer, fake_ac: FakeAc, **changes) -> None:
    """Use the AC's remote, after the settling time since the last command."""
    freezer.tick(timedelta(seconds=31))
    fake_ac.remote(**changes)
    await hass.async_block_till_done()


async def test_the_number_set_on_the_ac_becomes_the_target(
    hass, room, fake_ac, freezer
):
    """Pressing 20 on the remote means "feel like 20", wherever the AC was working."""
    await set_target(hass, 22.5)
    assert fake_ac.target_temperature != 20  # its working number, on whole degrees
    await remote(hass, freezer, fake_ac, target_temperature=20)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 20


async def test_a_direct_change_is_recorded_as_a_persons(hass, room, fake_ac, freezer):
    events = async_capture_events(hass, EVENT_CHANGE)
    await remote(hass, freezer, fake_ac, target_temperature=22)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22
    assert events[0].data["direct"] is True
    assert events[0].data["source"] == "person"


async def test_direct_change_stays_within_the_target_limits(
    hass, room, fake_ac, freezer
):
    events = async_capture_events(hass, EVENT_CHANGE)
    await remote(hass, freezer, fake_ac, target_temperature=14)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 16  # the house minimum
    assert events[-1].data["target_after"] == 16


async def test_a_change_on_the_ac_that_needs_heating_waits_to_protect_the_ac(
    hass, room, fake_ac, freezer
):
    """Turned up 3 while cooling: the room is now too cool. The AC goes off, and
    heating starts after the wait."""
    await warm(hass)
    await remote(hass, freezer, fake_ac, target_temperature=27)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 27
    assert fake_ac.hvac_mode == "off"
    assert only(room).decision.waiting_for == "heat"
    await tick(hass, freezer, 5)
    assert fake_ac.hvac_mode == "heat"


async def test_a_target_change_that_needs_heating_waits_to_protect_the_ac(
    hass, room, fake_ac, freezer
):
    await warm(hass)
    await set_target(hass, 27)
    runner = only(room)
    assert fake_ac.hvac_mode == "off"  # past the target, so cooling stops
    assert runner.decision.switch_at == runner.snapshot.time + timedelta(minutes=5)
    await tick(hass, freezer, 4)
    assert fake_ac.hvac_mode == "off"
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "heat"


async def test_switch_now_skips_the_wait_this_once(hass, room, fake_ac, freezer):
    events = async_capture_events(hass, EVENT_CHANGE)
    await warm(hass)
    await set_target(hass, 27)
    runner = only(room)
    await runner.async_switch_now(None)
    assert fake_ac.hvac_mode == "heat"
    assert events[-1].data["change"] == "switch_now"
    # The next switch waits again.
    await tick(hass, freezer, 1)
    await set_target(hass, 20)
    assert fake_ac.hvac_mode == "off"
    assert runner.decision.waiting_for == "cool"


async def test_a_mode_someone_picks_never_waits(hass, room, fake_ac):
    await warm(hass)
    await set_target(hass, 27)
    await set_mode(hass, "heat")
    assert fake_ac.hvac_mode == "heat"


@pytest.mark.parametrize(
    ("temperature", "target", "seen", "coming"),
    [(25, 27, "last_cooling", "heat"), (21, 18, "last_heating", "cool")],
)
async def test_the_wait_survives_a_restart(
    hass, room, fake_ac, freezer, temperature, target, seen, coming
):
    """When the AC was last seen cooling, and heating, are facts Local Warming keeps."""
    await tick(hass, freezer, 6)  # the cooling the room started in is long over
    set_sensors(hass, temperature=temperature, humidity=65)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == OTHER_WAY[coming]
    await set_target(hass, target)
    stopped = only(room).last_seen[seen]
    await tick(hass, freezer, 2)
    await hass.config_entries.async_reload(room.entry_id)
    await hass.async_block_till_done()
    runner = only(room)
    assert runner.decision.waiting_for == coming
    assert runner.decision.switch_at == stopped + timedelta(minutes=5)


async def test_a_restart_of_a_settled_room_sends_the_ac_nothing(hass, room, fake_ac):
    await warm(hass)
    assert fake_ac.hvac_mode == "cool"
    fake_ac.calls.clear()
    await hass.config_entries.async_reload(room.entry_id)
    await hass.async_block_till_done()
    assert fake_ac.calls == []


async def test_ac_reports_soon_after_a_command_are_not_direct_changes(
    hass, room, fake_ac, freezer
):
    await set_target(hass, 22)
    fake_ac.remote(target_temperature=26)  # within the settling time
    await hass.async_block_till_done()
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22
    # What the AC settled on is its value now, so a later report of something else
    # doesn't turn it into a change nobody made.
    await remote(hass, freezer, fake_ac, hvac_action="idle")
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22


async def test_ac_rounding_a_value_is_not_a_direct_change(hass, room, fake_ac, freezer):
    await remote(hass, freezer, fake_ac, target_temperature=24.4)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 24


async def test_turning_the_ac_off_shows_off(hass, room, fake_ac, freezer):
    await warm(hass)
    await remote(hass, freezer, fake_ac, hvac_mode="off")
    assert thermostat(hass).state == "off"


async def test_auto_leaves_a_comfortable_room_off(hass, room, fake_ac, freezer):
    """Off at the target, off while it stays in the band, on again outside it."""
    await warm(hass)
    assert fake_ac.hvac_mode == "cool"
    set_sensors(hass, temperature=23.5, humidity=65)  # feels just under the target
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "off"
    assert thermostat(hass).state == "auto"
    assert hass.states.get(STATUS).state == "idle"
    fake_ac.calls.clear()
    set_sensors(hass, temperature=23.8, humidity=65)  # drifting, still in the band
    await tick(hass, freezer, 30)
    assert fake_ac.calls == []
    await warm(hass)
    assert fake_ac.hvac_mode == "cool"


async def test_turning_the_ac_on_by_remote_forces_its_mode(
    hass, room, fake_ac, freezer
):
    await remote(hass, freezer, fake_ac, hvac_mode="off")
    await remote(hass, freezer, fake_ac, hvac_mode="heat")
    assert thermostat(hass).state == "heat"


async def test_ac_mode_local_warming_cannot_control_means_auto(
    hass, room, fake_ac, freezer
):
    await remote(hass, freezer, fake_ac, hvac_mode="dry")
    assert thermostat(hass).state == "auto"


async def test_fan_speed_picked_on_the_ac_is_held(hass, room, fake_ac, freezer):
    await remote(hass, freezer, fake_ac, fan_mode="high")
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "high"
    await remote(hass, freezer, fake_ac, fan_mode="auto")
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "auto"


async def test_only_mapped_fan_speeds_are_used(hass, fake_ac, freezer):
    """The room maps low and high only: medium is not offered, and picking it on the AC is auto."""
    set_sensors(hass)
    mapping = {"low": "low", "high": "high"}
    await setup_entry(hass, make_entry(rooms=[room_data(fan_speeds=mapping)]))
    assert thermostat(hass).attributes["fan_modes"] == ["auto", "low", "high"]
    await remote(hass, freezer, fake_ac, fan_mode="medium")
    assert thermostat(hass).attributes[ATTR_FAN_MODE] == "auto"


async def test_room_without_fan_speeds_leaves_the_fan_alone(hass, fake_ac, freezer):
    set_sensors(hass, temperature=27, humidity=65)
    await setup_entry(hass, make_entry(rooms=[room_data(fan_speeds={})]))
    await tick(hass, freezer, 10)
    assert not [call for call in fake_ac.calls if call[0] == "fan"]


async def test_readings_are_rounded_to_hundredths(hass, fake_ac):
    set_sensors(hass, temperature=22.123456, humidity=55.1)
    await setup_entry(hass, make_entry())
    for sensor in ("room_temperature", "feels_like", "outdoor_adjustment"):
        state = hass.states.get(f"sensor.living_room_local_warming_{sensor}").state
        assert len(state.partition(".")[2]) <= 2, (sensor, state)


# --- Outages ---


async def test_ac_unavailable_pauses_then_raises_a_repair(hass, room, fake_ac, freezer):
    fake_ac.remote(available=False)
    await hass.async_block_till_done()
    assert thermostat(hass).state == "unavailable"
    assert only(room).ac_available is False
    issues = ir.async_get(hass)
    assert not issues.issues
    await tick(hass, freezer, 10)
    assert len(issues.issues) == 1
    # Back with its own defaults: read fresh, not a direct change.
    fake_ac.remote(available=True, target_temperature=27)
    await hass.async_block_till_done()
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 24
    assert not issues.issues


async def test_a_change_soon_after_the_ac_comes_back_moves_the_target(
    hass, room, fake_ac, freezer
):
    """Seen in a real room: turned down 2 minutes after a reconnect, and ignored."""
    fake_ac.remote(available=False)
    await hass.async_block_till_done()
    await tick(hass, freezer, 0.2)
    fake_ac.remote(available=True)
    await hass.async_block_till_done()
    await remote(hass, freezer, fake_ac, target_temperature=22)
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22


async def test_failed_command_counts_as_unavailable(hass, room, fake_ac):
    fake_ac.fail = True
    await set_target(hass, 22)
    assert thermostat(hass).state == "unavailable"
    # The mode didn't take, so the setpoint and fan speed aren't sent after it.
    assert fake_ac.calls == [("mode", "cool")]


async def test_one_of_two_sensors_stopping_leaves_the_other(hass, fake_ac):
    window = "sensor.by_the_window"
    set_sensors(hass, temperature=24, humidity=65)
    hass.states.async_set(window, "23", {"unit_of_measurement": "°C"})
    rooms = [room_data(temperature_sensors=[TEMP, window])]
    entry = await setup_entry(hass, make_entry(rooms=rooms))
    assert only(entry).room_temperature == 23.5  # the average
    hass.states.async_set(window, "unavailable")
    await hass.async_block_till_done()
    assert only(entry).room_temperature == 24
    assert not ir.async_get(hass).issues


async def test_no_working_temperature_sensor_leaves_the_ac_and_raises_a_repair(
    hass, room, fake_ac
):
    set_sensors(hass, temperature="unavailable", humidity=65)
    await hass.async_block_till_done()
    await set_target(hass, 20)
    assert fake_ac.calls == []
    assert thermostat(hass).attributes["current_temperature"] is None
    assert ir.async_get(hass).async_get_issue(
        DOMAIN, f"no_room_temperature_{next(iter(room.subentries))}"
    )
    set_sensors(hass, temperature=23.5, humidity=65)
    await hass.async_block_till_done()
    assert not ir.async_get(hass).issues


async def test_broken_humidity_reading_counts_as_no_humidity(hass, room):
    set_sensors(hass, temperature=23.5, humidity="not a number")
    await hass.async_block_till_done()
    state = thermostat(hass)
    assert state.attributes.get("current_humidity") is None
    assert state.attributes["current_temperature"] == pytest.approx(23.5)


# --- Unusual ACs and units ---


async def test_ac_without_setpoint_or_fan_speeds(hass, fake_ac, freezer):
    fake_ac._attr_target_temperature = None
    fake_ac._attr_fan_modes = None
    fake_ac.async_write_ha_state()
    set_sensors(hass, temperature=26, humidity=65)
    await setup_entry(hass, make_entry())
    state = thermostat(hass)
    assert (
        state.attributes[ATTR_TEMPERATURE] is None
    )  # nothing to start from: waits for a person
    assert state.attributes["fan_modes"] == ["auto"]
    await set_target(hass, 22)
    # The target, less the 5 °C the room is too warm.
    assert ("setpoint", 17) in fake_ac.calls
    fake_ac.calls.clear()
    await remote(hass, freezer, fake_ac, target_temperature=None, hvac_mode="cool")
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 22


async def test_fahrenheit_house(hass, fake_ac):
    use_fahrenheit(hass, fake_ac)
    entry = await setup_entry(hass, make_entry())
    state = thermostat(hass)
    assert state.attributes[ATTR_TEMPERATURE] == 75  # the AC's 24 °C, shown in °F
    await set_target(hass, 71.6)  # 22 °C
    assert only(entry).target == pytest.approx(22)
    # The target less the 2.6 °C it's too warm, on a whole-°F step: 67 °F, which
    # this °C AC receives as 19.44 °C
    setpoint = [value for name, value in fake_ac.calls if name == "setpoint"][-1]
    assert setpoint == pytest.approx(19.44, abs=0.01)


def setpoints(fake_ac: FakeAc) -> list[float]:
    return [value for name, value in fake_ac.calls if name == "setpoint"]


async def test_the_ac_is_never_set_below_min_temperature(hass, fake_ac, freezer):
    """The AC says 16, but it goes no lower than 19: Min temperature says so."""
    set_sensors(hass, temperature=26, humidity=65)
    entry = await setup_entry(
        hass, make_entry(rooms=[room_data(overrides={"target_min": 19})])
    )
    fake_ac.calls.clear()
    await set_target(hass, 22)
    # The target less the 4 °C it's too warm would be 18.
    assert setpoints(fake_ac) == [19]
    await tick(hass, freezer, 1)
    assert setpoints(fake_ac) == [19]  # not asked again
    assert only(entry).decision.setpoint is None


async def test_min_temperature_between_the_acs_steps_rounds_inward(hass, fake_ac):
    set_sensors(hass, temperature=26, humidity=65)
    await setup_entry(
        hass, make_entry(rooms=[room_data(overrides={"target_min": 19.5})])
    )
    fake_ac.calls.clear()
    await set_target(hass, 22)
    assert setpoints(fake_ac) == [20]  # this AC takes whole degrees


async def test_the_ac_is_never_set_above_max_temperature(hass, fake_ac):
    fake_ac._attr_hvac_mode = "heat"
    fake_ac.async_write_ha_state()
    set_sensors(hass, temperature=18, humidity=50)
    await setup_entry(hass, make_entry(rooms=[room_data(overrides={"target_max": 25})]))
    # Without Max temperature this would be the AC's own highest, 30.
    assert setpoints(fake_ac) == [25]


# --- An AC that doesn't take every setpoint it says it does ---


async def jitter(hass: HomeAssistant, freezer, *temperatures: float) -> None:
    for temperature in temperatures:
        freezer.tick(timedelta(minutes=1))
        set_sensors(hass, temperature=temperature, humidity=65)
        await hass.async_block_till_done()


async def refused(hass: HomeAssistant, fake_ac: FakeAc) -> MockConfigEntry:
    """The AC says 16, but goes no lower than 19, and is asked for less."""
    fake_ac.lowest = 19
    set_sensors(hass, temperature=26, humidity=65)
    entry = await setup_entry(hass, make_entry())
    fake_ac.calls.clear()
    await set_target(hass, 22)
    await hass.async_block_till_done()  # the check the AC's answer brings
    return entry


async def test_a_setpoint_the_ac_refuses_is_not_asked_for_again(hass, fake_ac, freezer):
    entry = await refused(hass, fake_ac)
    (asked,) = setpoints(fake_ac)
    assert asked < 19
    assert fake_ac.target_temperature == 19
    await jitter(hass, freezer, 26.2, 25.8, 26.4, 26)
    assert setpoints(fake_ac) == [asked]
    assert hass.states.get(STATUS).state == "cool"
    assert only(entry).decision.setpoint is None


async def test_what_the_ac_refused_is_remembered_through_a_restart(
    hass, fake_ac, freezer
):
    entry = await refused(hass, fake_ac)
    fake_ac.calls.clear()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await jitter(hass, freezer, 26.2)
    assert setpoints(fake_ac) == []


async def test_the_ac_going_further_forgets_what_it_refused(hass, fake_ac, freezer):
    entry = await refused(hass, fake_ac)
    fake_ac.lowest = None  # say someone changed the AC's own limit
    fake_ac.calls.clear()
    await remote(hass, freezer, fake_ac, target_temperature=18)
    assert only(entry).ac_lowest is None
    # 18 becomes the target, and the room is still too warm: lower than 18 again.
    assert setpoints(fake_ac)[-1] < 18


async def test_a_heating_setpoint_the_ac_refuses_is_not_asked_for_again(
    hass, fake_ac, freezer
):
    fake_ac._attr_hvac_mode = "heat"
    fake_ac.highest = 27
    fake_ac.async_write_ha_state()
    set_sensors(hass, temperature=18, humidity=65)
    entry = await setup_entry(hass, make_entry())
    (asked,) = setpoints(fake_ac)
    assert asked > 27
    await jitter(hass, freezer, 17.8, 18.2, 18)
    assert setpoints(fake_ac) == [asked]
    await hass.config_entries.async_reload(entry.entry_id)  # kept over a restart
    await hass.async_block_till_done()
    await jitter(hass, freezer, 17.8)
    assert setpoints(fake_ac) == [asked]
    fake_ac.highest = None
    await remote(hass, freezer, fake_ac, target_temperature=30)
    assert only(entry).ac_highest is None


async def test_an_ac_showing_no_setpoint_after_a_command_teaches_nothing(
    hass, room, fake_ac
):
    await warm(hass)
    fake_ac.remote(target_temperature=None)  # within the settling time
    await hass.async_block_till_done()
    assert (only(room).ac_lowest, only(room).ac_highest) == (None, None)


async def test_logbook_describes_changes_in_plain_words(hass):
    from custom_components.local_warming import logbook

    described = {}
    logbook.async_describe_events(
        hass, lambda domain, event, describe: described.setdefault(event, describe)
    )
    describe = described[EVENT_CHANGE]
    base = {
        "room": "Living room",
        "direct": False,
        "target_after": 21.5,
        "mode": "fan_only",
        "fan_mode": "high",
    }

    def message(**changes):
        return describe(Event(EVENT_CHANGE, base | changes))["message"]

    assert message(change="target") == "set to feel like 21.5"
    assert message(change="mode", direct=True) == "switched to fan only on the AC"
    assert message(change="fan") == "fan set to high"


async def test_thermostats_have_the_local_warming_fire_icon(hass, room):
    """So the entity picker tells them apart from the AC's own thermostat."""
    icons = await async_get_icons(hass, "entity", integrations={"local_warming"})
    assert icons["local_warming"]["climate"]["thermostat"]["default"] == "mdi:fire"


# --- Decided afresh: Off and a held fan speed are sent again ---


async def test_off_tries_again_when_the_ac_did_not_turn_off(
    hass, room, fake_ac, freezer
):
    await warm(hass)
    fake_ac.fail = True
    await set_mode(hass, "off")
    fake_ac.fail = False
    fake_ac.calls.clear()
    await tick(hass, freezer, 59 / 60)
    assert fake_ac.calls == []  # a minute later, not before
    await tick(hass, freezer, 1 / 60)
    assert thermostat(hass).state == "off"
    assert fake_ac.hvac_mode == "off"


async def test_a_held_fan_speed_tries_again_when_the_ac_did_not_take_it(
    hass, room, fake_ac, freezer
):
    await warm(hass)
    fake_ac.fail = True
    await set_fan(hass, "medium")
    fake_ac.fail = False
    await tick(hass, freezer, 1)
    assert fake_ac.fan_mode == "medium"


async def strong_fan_room(hass: HomeAssistant, fake_ac: FakeAc) -> MockConfigEntry:
    """A bedroom 0.6 above its target of 22, with the AC off."""
    set_sensors(hass, temperature=22.63, humidity=51)
    fake_ac._attr_hvac_mode = "off"
    entry = make_entry(rooms=[room_data(overrides=STRONG_FAN)])
    entry = await setup_entry(hass, entry)
    fake_ac.calls.clear()
    await set_target(hass, 22)
    await hass.async_block_till_done()
    return entry


async def test_a_strong_fan_never_sets_off_heating_and_cooling_in_turn(hass, fake_ac):
    """The house, 2026-12-05: a bedroom 0.6 above its target, where the fan reaches
    people strongly. Fan only made it feel too cool, heating started and stopped at
    once, and the fan started again, about once a second."""
    await strong_fan_room(hass, fake_ac)
    # Medium, since high would feel too cool; and nothing after those two.
    assert fake_ac.calls == [("mode", "fan_only"), ("fan", "medium")]


async def test_fan_only_that_leaves_the_room_too_warm_gives_way_to_cooling(
    hass, fake_ac, freezer
):
    entry = await strong_fan_room(hass, fake_ac)
    assert fake_ac.hvac_mode == "fan_only"
    await tick(hass, freezer, 9)
    assert fake_ac.hvac_mode == "fan_only"
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "cool"
    assert only(entry).fan_only_since is None


async def test_fan_onlys_ten_minutes_count_through_a_restart(hass, fake_ac, freezer):
    entry = await strong_fan_room(hass, fake_ac)
    await tick(hass, freezer, 4)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await tick(hass, freezer, 5)
    assert fake_ac.hvac_mode == "fan_only"
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "cool"


# --- The fan when it's hot outside ---


async def hot_outside_room(hass: HomeAssistant, **options) -> MockConfigEntry:
    """A room that feels like 22, its target, with the AC off and 22 outside."""
    set_sensors(hass, temperature=22, humidity=50)
    set_outdoor(hass, 22)
    options = DEFAULTS | {"outdoor_shift": False} | options
    entry = make_entry(data={"outdoor_temperature": OUTDOOR}, options=options)
    entry = await setup_entry(hass, entry)
    await set_target(hass, 22)
    await hass.async_block_till_done()
    return entry


async def test_getting_hot_outside_runs_the_fan(hass, fake_ac):
    fake_ac._attr_hvac_mode = "off"
    await hot_outside_room(hass)
    assert fake_ac.hvac_mode == "off"
    set_outdoor(hass, 23.9)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "off"
    set_outdoor(hass, 24.1)
    await hass.async_block_till_done()
    assert (fake_ac.hvac_mode, fake_ac.fan_mode) == ("fan_only", "low")
    set_outdoor(hass, 23.5)  # less hot, but not by enough to stop
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "fan_only"
    set_outdoor(hass, 22.9)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "off"


async def test_an_outdoor_reading_that_drops_out_leaves_the_fan_running(hass, fake_ac):
    """A flaky outdoor sensor mustn't turn the AC off and on."""
    fake_ac._attr_hvac_mode = "off"
    await hot_outside_room(hass)
    set_outdoor(hass, 24.1)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "fan_only"
    fake_ac.calls.clear()
    for reading in ("unavailable", 24.1) * 4:
        set_outdoor(hass, reading)
        await hass.async_block_till_done()
    assert fake_ac.calls == []
    assert fake_ac.hvac_mode == "fan_only"


async def test_an_outdoor_reading_that_barely_moves_runs_no_check(hass, fake_ac):
    fake_ac._attr_hvac_mode = "off"
    entry = await hot_outside_room(hass)
    checks = only(entry).checks
    set_outdoor(hass, 22.05)
    await hass.async_block_till_done()
    assert only(entry).checks == checks


async def test_the_fan_when_hot_outside_can_be_turned_off(hass, fake_ac):
    fake_ac._attr_hvac_mode = "off"
    await hot_outside_room(hass, hot_outside_fan=False)
    set_outdoor(hass, 30)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "off"


async def test_without_an_outdoor_source_fan_only_stops_at_the_target(hass, fake_ac):
    fake_ac.remote(hvac_mode="off")
    set_sensors(hass, temperature=24, humidity=50)
    await setup_entry(hass, make_entry())
    await set_mode(hass, "auto")  # a room found off starts Off
    set_sensors(hass, temperature=24.7, humidity=50)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "fan_only"
    set_sensors(hass, temperature=23.9, humidity=50)
    await hass.async_block_till_done()
    assert fake_ac.hvac_mode == "off"


@pytest.mark.parametrize("broken", ["inf", "-inf", "nan"])
async def test_a_reading_that_isnt_a_real_number_counts_as_unavailable(
    hass, room, fake_ac, broken
):
    set_sensors(hass, temperature=broken, humidity=broken)
    await hass.async_block_till_done()
    assert only(room).room_temperature is None
    assert only(room).humidity is None
    assert fake_ac.calls == []
