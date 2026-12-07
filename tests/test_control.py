"""Local Warming on or off for a room: off, the thermostat works like a normal AC's."""

from datetime import timedelta

from homeassistant.components.climate import HVACMode
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.local_warming.const import EVENT_CHANGE

from .conftest import (
    CONTROL,
    STATUS,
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


async def start(hass: HomeAssistant, **room):
    set_sensors(hass, temperature=23.5, humidity=65)
    entry = await setup_entry(hass, make_entry(rooms=[room_data(**room)]))
    await set_target(hass, 22.5)
    return entry


async def test_each_room_has_a_local_warming_switch_on_by_default(hass, fake_ac):
    await start(hass)
    assert hass.states.get(CONTROL).state == "on"


async def test_a_rooms_entities_are_named_apart_from_an_ac_with_the_rooms_name(
    hass, fake_ac
):
    await start(hass)
    assert thermostat(hass).name == "Living room Local Warming"
    assert hass.states.get(STATUS).name == "Living room Local Warming Status"
    assert hass.states.get(CONTROL).name == "Living room Local Warming Enabled"


async def test_off_leaves_the_ac_as_it_is_and_shows_it(hass, fake_ac: FakeAc):
    await start(hass)
    fake_ac.calls.clear()
    events = async_capture_events(hass, EVENT_CHANGE)
    fake_ac._attr_current_temperature = 24.5
    fake_ac.async_write_ha_state()
    await turn(hass, False)
    assert hass.states.get(CONTROL).state == "off"
    assert fake_ac.calls == []
    state = thermostat(hass)
    assert state.state == fake_ac.hvac_mode
    assert state.attributes[ATTR_TEMPERATURE] == fake_ac.target_temperature
    assert state.attributes["current_temperature"] == 24.5
    assert state.attributes["min_temp"] == 16  # the AC's own range
    assert state.attributes["max_temp"] == 30
    assert state.attributes["target_temp_step"] == 1
    assert HVACMode.AUTO not in state.attributes["hvac_modes"]  # the AC has no auto
    (event,) = events
    assert event.data["change"] == "control_off"


async def test_off_the_thermostat_sets_the_ac_directly(hass, fake_ac: FakeAc):
    entry = await start(hass)
    await turn(hass, False)
    await set_target(hass, 19)
    assert fake_ac.target_temperature == 19
    await set_mode(hass, "heat")
    assert fake_ac.hvac_mode == "heat"
    await set_fan(hass, "high")
    assert fake_ac.fan_mode == "high"
    assert thermostat(hass).attributes["fan_mode"] == "high"
    room = only(entry)
    assert (room.target, room.mode, room.fan_mode) == (22.5, "auto", "auto")


async def test_off_auto_is_the_acs_own_auto(hass, fake_ac: FakeAc):
    fake_ac._attr_hvac_modes = [*fake_ac._attr_hvac_modes, HVACMode.HEAT_COOL]
    await start(hass)
    await turn(hass, False)
    await set_mode(hass, "auto")
    assert fake_ac.hvac_mode == "heat_cool"
    assert thermostat(hass).state == "auto"


async def test_off_a_fan_speed_the_room_doesnt_use_shows_as_auto(hass, fake_ac):
    await start(hass, fan_speeds={"low": "low"})
    await turn(hass, False)
    fake_ac.remote(fan_mode="high")
    await hass.async_block_till_done()
    assert thermostat(hass).attributes["fan_mode"] == "auto"


async def test_off_the_remote_is_not_a_target_change(hass, fake_ac, freezer):
    entry = await start(hass)
    await turn(hass, False)
    events = async_capture_events(hass, EVENT_CHANGE)
    freezer.tick(timedelta(seconds=31))  # past the settling time
    fake_ac.remote(target_temperature=18, hvac_mode="heat")
    await hass.async_block_till_done()
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == 18
    assert thermostat(hass).state == "heat"
    assert only(entry).target == 22.5
    assert events == []


async def test_off_local_warming_does_nothing(hass, fake_ac: FakeAc, freezer):
    await start(hass, people=["person.anna"])
    where(hass, anna="home")
    await turn(hass, False)
    fake_ac.calls.clear()
    set_sensors(hass, temperature=30, humidity=65)
    where(hass, anna="not_home")
    await tick(hass, freezer, 30)
    assert fake_ac.calls == []  # no control, and no Away


async def test_back_on_the_feels_like_target_returns_in_auto(hass, fake_ac, freezer):
    entry = await start(hass)
    await set_mode(hass, "cool")
    await turn(hass, False)
    await set_target(hass, 18)
    events = async_capture_events(hass, EVENT_CHANGE)
    await turn(hass, True)
    state = thermostat(hass)
    assert state.attributes[ATTR_TEMPERATURE] == 22.5
    assert state.state == "auto"
    assert state.attributes["min_temp"] == 16  # the target limits again
    assert events[0].data["change"] == "control_on"
    await tick(hass, freezer, 1)
    assert only(entry).target == 22.5  # the AC's 18 is not a target change


async def test_cooling_while_off_still_counts_for_the_wait(hass, fake_ac, freezer):
    """Off, the AC cooled until a moment ago. Back on, heating waits to protect it."""
    entry = await start(hass)
    await turn(hass, False)
    assert fake_ac.hvac_mode == "cool"
    await tick(hass, freezer, 20)
    set_sensors(hass, temperature=18, humidity=65)  # seen cooling, 20 minutes on
    await hass.async_block_till_done()
    fake_ac.remote(hvac_mode="off")
    await hass.async_block_till_done()
    await turn(hass, True)
    assert fake_ac.hvac_mode == "off"
    assert only(entry).decision.waiting_for == "heat"
    await tick(hass, freezer, 5)
    assert fake_ac.hvac_mode == "heat"


async def test_off_lasts_through_a_restart(hass, fake_ac):
    entry = await start(hass)
    await turn(hass, False)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(CONTROL).state == "off"
    assert thermostat(hass).attributes[ATTR_TEMPERATURE] == fake_ac.target_temperature


async def test_turning_on_when_on_changes_nothing(hass, fake_ac):
    await start(hass)
    events = async_capture_events(hass, EVENT_CHANGE)
    await turn(hass, True)
    assert events == []


async def test_back_on_while_the_ac_is_offline_waits_for_it(hass, fake_ac, freezer):
    entry = await start(hass)
    await turn(hass, False)
    await set_target(hass, 18)
    fake_ac.remote(available=False)
    await hass.async_block_till_done()
    await turn(hass, True)
    fake_ac.remote(available=True)
    await hass.async_block_till_done()
    await tick(hass, freezer, 1)
    assert only(entry).target == 22.5


async def test_off_with_the_ac_not_loaded_yet_waits_for_it(hass, fake_ac: FakeAc):
    entry = await start(hass)
    await turn(hass, False)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_remove(fake_ac.entity_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert thermostat(hass).state == "unavailable"
    fake_ac.async_write_ha_state()
    await hass.async_block_till_done()
    assert thermostat(hass).state == fake_ac.hvac_mode
