"""The safety stop: Local Warming never keeps changing an AC."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.local_warming.const import DOMAIN

from .conftest import (
    RESUME,
    STATUS,
    SWITCH_NOW,
    FakeAc,
    only,
    press,
    set_fan,
    set_mode,
    set_sensors,
    set_target,
    tick,
    turn,
)

# The design's own numbers, not the code's: more than 6 mode changes, or more than 20
# commands of any kind, inside 10 minutes.
MODE_CHANGE_CAP = 6
COMMAND_CAP = 20


async def swing(hass: HomeAssistant, times: int, humidity: float = 65) -> None:
    """The room swings warm and back, so Auto starts cooling and stops, each time."""
    for _ in range(times):
        set_sensors(hass, temperature=26, humidity=humidity)
        await hass.async_block_till_done()
        set_sensors(hass, temperature=23.3, humidity=humidity)
        await hass.async_block_till_done()


def modes(fake_ac: FakeAc) -> list[str]:
    return [value for what, value in fake_ac.calls if what == "mode"]


def repair(hass: HomeAssistant, entry):
    room_id = only(entry).room_id
    return ir.async_get(hass).async_get_issue(DOMAIN, f"safety_stop_{room_id}")


async def stop(hass: HomeAssistant, fake_ac: FakeAc) -> None:
    await swing(hass, MODE_CHANGE_CAP)
    assert hass.states.get(STATUS).state == "stopped"
    fake_ac.calls.clear()


async def test_too_many_mode_changes_stop_the_room(hass, room, fake_ac):
    await swing(hass, 2)
    assert modes(fake_ac) == ["cool", "off", "cool", "off"]
    assert hass.states.get(STATUS).state == "idle"
    assert repair(hass, room) is None
    await swing(hass, MODE_CHANGE_CAP)
    assert len(modes(fake_ac)) == MODE_CHANGE_CAP
    assert fake_ac.hvac_mode == "off"
    assert hass.states.get(STATUS).state == "stopped"
    assert repair(hass, room) is not None
    assert only(room).history.records[-1]["change"] == "safety_stop"
    # Stopped, the AC is sent nothing more, whatever the room does.
    fake_ac.calls.clear()
    await swing(hass, 3)
    assert fake_ac.calls == []
    assert (
        len([r for r in only(room).history.records if r["change"] == "safety_stop"])
        == 1
    )


async def test_changes_spread_out_never_stop_the_room(hass, room, fake_ac, freezer):
    for _ in range(MODE_CHANGE_CAP * 2):
        await swing(hass, 1)
        await tick(hass, freezer, 6)
    assert modes(fake_ac) == ["cool", "off"] * MODE_CHANGE_CAP * 2
    assert hass.states.get(STATUS).state == "idle"


async def test_seven_mode_changes_inside_ten_minutes_stop_the_room(
    hass, room, fake_ac, freezer
):
    """Spread over nine minutes, so the ten minutes are counted, not a burst."""
    await set_mode(hass, "auto")  # counting starts from nothing
    for _ in range(3):
        await swing(hass, 1)
        await tick(hass, freezer, 3)
    assert modes(fake_ac) == ["cool", "off"] * 3
    assert hass.states.get(STATUS).state == "idle"
    set_sensors(hass, temperature=26, humidity=65)  # the seventh, at nine minutes
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "stopped"
    assert len(modes(fake_ac)) == 6


async def test_changes_a_person_asks_for_do_not_count(hass, room, fake_ac):
    for _ in range(MODE_CHANGE_CAP * 2):
        await set_target(hass, 20)
        await set_target(hass, 28)
    assert len(modes(fake_ac)) >= MODE_CHANGE_CAP * 2
    assert hass.states.get(STATUS).state == "heat_soon"


async def test_too_many_commands_of_any_kind_stop_the_room(hass, room, fake_ac):
    """An AC that never takes the fan speed it is sent would be sent it for ever."""

    async def ignore(fan_mode: str) -> None:
        fake_ac.calls.append(("fan", fan_mode))

    fake_ac.async_set_fan_mode = ignore
    await set_mode(hass, "cool")
    await set_fan(hass, "high")
    fake_ac.calls.clear()
    for step in range(COMMAND_CAP * 2):
        set_sensors(hass, temperature=26 + step % 2, humidity=65)
        await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "stopped"
    # The AC was running, so it is turned off, once.
    assert fake_ac.calls[-1] == ("mode", "off")
    assert modes(fake_ac) == ["off"]
    assert len(fake_ac.calls) == COMMAND_CAP + 1
    assert fake_ac.hvac_mode == "off"


async def test_resume_starts_the_room_again(hass, room, fake_ac):
    await stop(hass, fake_ac)
    set_sensors(hass, temperature=26, humidity=65)
    await hass.async_block_till_done()
    assert fake_ac.calls == []
    await press(hass, RESUME)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "cool"
    assert fake_ac.hvac_mode == "cool"
    assert repair(hass, room) is None
    # Counting starts again from nothing.
    await swing(hass, 2)
    assert hass.states.get(STATUS).state == "idle"


async def test_choosing_a_mode_starts_the_room_again(hass, room, fake_ac):
    await stop(hass, fake_ac)
    await set_mode(hass, "cool")
    assert fake_ac.hvac_mode == "cool"
    assert hass.states.get(STATUS).state == "manual"
    assert repair(hass, room) is None


async def test_turning_local_warming_off_clears_the_stop(hass, room, fake_ac):
    await stop(hass, fake_ac)
    await turn(hass, False)
    await turn(hass, True)
    assert hass.states.get(STATUS).state == "idle"
    assert repair(hass, room) is None


async def test_a_target_change_does_not_start_a_stopped_room(hass, room, fake_ac):
    await stop(hass, fake_ac)
    await set_target(hass, 20)
    assert fake_ac.calls == []
    assert hass.states.get(STATUS).state == "stopped"


async def test_a_stopped_room_stays_stopped_over_a_restart(hass, room, fake_ac):
    await stop(hass, fake_ac)
    assert await hass.config_entries.async_reload(room.entry_id)
    await hass.async_block_till_done()
    set_sensors(hass, temperature=26, humidity=65)
    await hass.async_block_till_done()
    assert fake_ac.calls == []
    assert hass.states.get(STATUS).state == "stopped"
    assert repair(hass, room) is not None


async def test_an_ac_already_off_is_sent_nothing_when_the_room_stops(
    hass, room, fake_ac
):
    await press(hass, RESUME)  # nothing to resume
    await set_mode(hass, "auto")  # counting starts from nothing
    await swing(hass, MODE_CHANGE_CAP // 2)
    assert fake_ac.hvac_mode == "off"
    fake_ac.calls.clear()
    set_sensors(hass, temperature=26, humidity=65)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "stopped"
    assert fake_ac.calls == []


async def test_a_stop_the_ac_didnt_take_is_tried_again_a_minute_later(
    hass, room, fake_ac, freezer
):
    async def ignore(fan_mode: str) -> None:
        fake_ac.calls.append(("fan", fan_mode))
        fake_ac.fail = len(fake_ac.calls) == COMMAND_CAP  # the stop's off fails

    fake_ac.async_set_fan_mode = ignore
    await set_mode(hass, "cool")
    await set_fan(hass, "high")
    fake_ac.calls.clear()
    for step in range(COMMAND_CAP * 2):
        set_sensors(hass, temperature=26 + step % 2, humidity=65)
        await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "stopped"
    assert fake_ac.hvac_mode == "cool"
    assert len(fake_ac.calls) == COMMAND_CAP + 1  # not tried again at every reading
    fake_ac.fail = False
    await tick(hass, freezer, 1)
    assert fake_ac.hvac_mode == "off"
    # Off now, the AC is left alone, even when someone turns it on by hand.
    fake_ac.calls.clear()
    fake_ac.remote(hvac_mode="cool")
    await tick(hass, freezer, 2)
    assert fake_ac.calls == []
    assert hass.states.get(STATUS).state == "stopped"


async def test_switch_now_does_not_count(hass, room, fake_ac):
    """A person asked for it, so the mode change it sends never stops the room.

    (Resume starts the count again, so it has nothing to add to.)"""
    set_sensors(hass, temperature=25, humidity=65)  # warm, so the AC is cooling
    await hass.async_block_till_done()
    for target in (27, 20) * (MODE_CHANGE_CAP + 1):
        await set_target(hass, target)  # the other way: off, and a wait
        await press(hass, SWITCH_NOW)
    assert fake_ac.hvac_mode == "cool"
    assert hass.states.get(STATUS).state == "cool"
