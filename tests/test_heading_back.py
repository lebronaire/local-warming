"""Auto goes by the room's own trend: a room heading back to its target is left alone,
and so is one the AC has just carried past it."""

import pytest
from homeassistant.core import HomeAssistant

from custom_components.local_warming.const import DEFAULTS

from .conftest import (
    STATUS,
    FakeAc,
    make_entry,
    only,
    room_data,
    set_mode,
    set_sensors,
    set_target,
    setup_entry,
    tick,
    turn,
)

OLD = {key: value for key, value in DEFAULTS.items() if "_side" not in key}


async def start(hass: HomeAssistant):
    """A room that feels like 22, its AC cooling as Local Warming starts.

    Too humid for fan only, and no outdoor shift, to keep the numbers plain.
    """
    set_sensors(hass, temperature=22, humidity=65)
    entry = await setup_entry(
        hass, make_entry(options=DEFAULTS | {"outdoor_shift": False})
    )
    return only(entry)


def why(hass: HomeAssistant) -> str | None:
    return hass.states.get(STATUS).attributes["reason"]


async def test_a_room_just_cooled_is_not_heated_for_an_hour(
    hass, fake_ac: FakeAc, freezer
):
    """The AC carried the room a little past its target. It did that itself."""
    room = await start(hass)
    await set_target(hass, room.feels_like + 1)
    assert fake_ac.hvac_mode == "off"
    assert room.decision.waiting_for is None
    state = hass.states.get(STATUS)
    assert state.state == "idle"
    under, over = room.target - 2, room.target + 0.5
    assert state.attributes["comfortable_from"] == round(under, 1)
    assert state.attributes["comfortable_to"] == round(over, 1)
    assert why(hass) == f"Just cooled. Heating starts at {under:.1f}°."
    # The hour ending is a moment a check is due: nothing else has changed.
    await tick(hass, freezer, 60)
    assert fake_ac.hvac_mode == "heat"
    assert why(hass) == f"Heating until it feels like {room.target:.1f}°."


async def test_a_room_cooling_down_by_itself_is_left_alone_while_it_is(
    hass, fake_ac: FakeAc, freezer
):
    room = await start(hass)
    await set_mode(hass, "off")  # readings are kept whatever the room is set to
    await tick(hass, freezer, 61)
    set_sensors(hass, temperature=23, humidity=65)
    await tick(hass, freezer, 10)
    set_sensors(hass, temperature=22.6, humidity=65)
    await hass.async_block_till_done()
    await set_target(hass, room.feels_like - 1)
    await set_mode(hass, "auto")
    assert fake_ac.hvac_mode == "off"
    assert (
        why(hass)
        == f"Cooling down by itself. Cooling starts at {room.target + 2:.1f}°."
    )
    # Half an hour with no reading any closer, and it isn't heading back any more.
    await tick(hass, freezer, 30)
    assert fake_ac.hvac_mode == "cool"
    # What the AC does to the room says nothing about what the room does alone.
    assert room.readings == ()


async def test_a_room_with_local_warming_off_gives_no_reason(hass, fake_ac: FakeAc):
    await start(hass)
    await turn(hass, False)
    assert why(hass) is None


@pytest.mark.parametrize(
    ("version", "house", "room", "kept"),
    [
        # Once one distance, the same both sides.
        (1, {"tolerance": 0.8}, {"tolerance": 1.2}, {"near_side": 1.2}),
        # Then four start points, by the weather.
        (
            2,
            {
                "warm_cool_over": 0.8,
                "cold_heat_under": 0.6,
                "warm_heat_under": 2.0,
                "cold_cool_over": 2.5,
            },
            {"warm_cool_over": 1.2, "cold_cool_over": 3.0},
            {"near_side": 1.2, "far_side": 3.0},
        ),
    ],
)
async def test_a_saved_comfortable_range_carries_over(
    hass, fake_ac: FakeAc, version, house, room, kept
):
    set_sensors(hass)
    entry = await setup_entry(
        hass,
        make_entry(
            options=OLD | house,
            rooms=[
                room_data(overrides=room | {"activity": 0.8}),
                room_data(name="Bedroom", ac="climate.other", overrides={}),
            ],
            minor_version=version,
        ),
    )
    assert entry.minor_version == 3
    assert entry.options == DEFAULTS | {"near_side": 0.8}
    lounge, bedroom = entry.get_subentries_of_type("room")
    assert lounge.data["overrides"] == kept | {"activity": 0.8}
    assert bedroom.data["overrides"] == {}
    settings = entry.runtime_data.rooms[lounge.subentry_id].settings
    assert (settings["near_side"], settings["far_side"]) == (
        1.2,
        kept.get("far_side", 2.0),
    )
