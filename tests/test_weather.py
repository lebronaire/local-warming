"""Auto works with the weather: a room in a hot week, a cold week and a hot day."""

from homeassistant.core import HomeAssistant

from custom_components.local_warming.const import DEFAULTS

from .conftest import (
    OUTDOOR,
    STATUS,
    FakeAc,
    make_entry,
    only,
    room_data,
    set_outdoor,
    set_sensors,
    set_target,
    setup_entry,
    tick,
)

OLD = {key: value for key, value in DEFAULTS.items() if "_over" not in key}
OLD = {key: value for key, value in OLD.items() if "_under" not in key}


async def start(hass: HomeAssistant, outdoor: float):
    """A room that feels like 22, cooling, in a house whose recent weather is outdoor.

    Too humid for fan only, and no outdoor shift, to keep the numbers plain.
    """
    set_sensors(hass, temperature=22, humidity=65)
    set_outdoor(hass, outdoor)
    entry = await setup_entry(
        hass,
        make_entry(
            data={"outdoor_temperature": OUTDOOR},
            options=DEFAULTS | {"outdoor_shift": False, "hot_outside_fan": False},
        ),
    )
    room = only(entry)
    assert room.house.running_average == outdoor
    return room


def why(hass: HomeAssistant) -> str | None:
    return hass.states.get(STATUS).attributes["reason"]


async def test_in_a_hot_week_a_room_a_little_cool_is_left_to_warm_up(
    hass, fake_ac: FakeAc
):
    room = await start(hass, outdoor=30)
    await set_target(hass, room.feels_like + 1)
    assert fake_ac.hvac_mode == "off"
    assert room.decision.waiting_for is None
    state = hass.states.get(STATUS)
    assert state.state == "idle"
    under, over = room.target - 2, room.target + 0.5
    assert state.attributes["comfortable_from"] == round(under, 1)
    assert state.attributes["comfortable_to"] == round(over, 1)
    assert why(hass) == (
        f"Warm weather. Cooling starts at {over:.1f}°, heating at {under:.1f}°."
    )


async def test_in_a_cold_week_the_same_room_is_heated(hass, fake_ac: FakeAc, freezer):
    room = await start(hass, outdoor=5)
    await set_target(hass, room.feels_like + 1)
    assert fake_ac.hvac_mode == "off"
    assert room.decision.waiting_for == "heat"
    assert why(hass) is None  # the wait says why
    await tick(hass, freezer, 5)
    assert fake_ac.hvac_mode == "heat"
    assert why(hass) == f"Heating until it feels like {room.target:.1f}°."


async def test_a_hot_day_in_a_cold_week_is_warm_weather(hass, fake_ac: FakeAc):
    room = await start(hass, outdoor=5)
    set_outdoor(hass, 30)
    await hass.async_block_till_done()
    assert room.house.running_average == 5
    await set_target(hass, room.feels_like + 1)
    assert fake_ac.hvac_mode == "off"
    assert room.decision.waiting_for is None
    assert why(hass).startswith("Warm weather.")


async def test_a_room_with_local_warming_off_gives_no_reason(hass, fake_ac: FakeAc):
    from .conftest import turn

    await start(hass, outdoor=30)
    await turn(hass, False)
    assert why(hass) is None


async def test_a_saved_comfortable_range_carries_over_to_the_near_sides(
    hass, fake_ac: FakeAc
):
    """Before there were four start points there was one, the same both sides."""
    set_sensors(hass)
    entry = await setup_entry(
        hass,
        make_entry(
            options=OLD | {"tolerance": 0.8},
            rooms=[
                room_data(overrides={"tolerance": 1.2, "activity": 0.8}),
                room_data(name="Bedroom", ac="climate.other", overrides={}),
            ],
            minor_version=1,
        ),
    )
    assert entry.minor_version == 2
    assert entry.options == DEFAULTS | {"warm_cool_over": 0.8, "cold_heat_under": 0.8}
    lounge, bedroom = entry.get_subentries_of_type("room")
    assert lounge.data["overrides"] == {
        "warm_cool_over": 1.2,
        "cold_heat_under": 1.2,
        "activity": 0.8,
    }
    assert bedroom.data["overrides"] == {}
    settings = entry.runtime_data.rooms[lounge.subentry_id].settings
    assert (settings["warm_cool_over"], settings["warm_heat_under"]) == (1.2, 2.0)
