"""The commands the panel calls."""

import hashlib
from pathlib import Path

import pytest
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from custom_components.local_warming.const import DEFAULTS, DOMAIN, SIGNAL_STATUS

from .conftest import (
    AC,
    HUMIDITY,
    OUTDOOR,
    TEMP,
    THERMOSTAT,
    call,
    make_entry,
    only,
    room_data,
    set_outdoor,
    set_sensors,
    setup_entry,
)

BEDROOM_AC = "climate.bedroom_ac"


class Panel:
    """The panel's connection, opened at its first command, once the house is set up.

    (The test web server can't take new paths once a client connects; Home Assistant's can.)
    """

    def __init__(self, hass, connect) -> None:
        self.hass = hass
        self.connect = connect
        self.client = None

    async def __call__(self, command: str, **fields):
        if self.client is None:
            self.client = await self.connect(self.hass)
        await self.client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **fields})
        reply = await self.client.receive_json()
        # A save reloads the house after replying; let that finish before the next command.
        await self.hass.async_block_till_done()
        return reply

    async def event(self, timeout: float | None = None):
        return (await self.client.receive_json(timeout=timeout))["event"]


@pytest.fixture
def ws(hass, hass_ws_client) -> Panel:
    return Panel(hass, hass_ws_client)


@pytest.fixture
async def no_house(hass):
    """Local Warming installed, but its house not set up."""
    assert await async_setup_component(hass, DOMAIN, {})


@pytest.fixture
async def house(hass, fake_ac):
    set_sensors(hass, temperature=22, humidity=50)
    set_outdoor(hass, 30)
    return await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))


def room_id(entry) -> str:
    return next(iter(entry.subentries))


# --- Status ---


async def test_status_says_what_each_room_is_doing_and_follows_changes(hass, house, ws):
    reply = await ws("subscribe_status")
    assert reply["success"]
    status = await ws.event()
    assert status["running"]
    (room,) = status["rooms"]
    assert room["name"] == "Living room"
    assert room["room_temperature"] == "22°"
    assert room["recent"] == []

    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 23})
    (room,) = (await ws.event())["rooms"]
    assert room["target"] == "23°"
    assert room["recent"][0]["text"] == "Set to feel like 23°"


async def test_status_lists_manual_changes(hass, house, ws):
    await call(hass, "set_hvac_mode", hvac_mode="cool")
    await call(hass, "set_fan_mode", fan_mode="high")
    await ws("subscribe_status")
    (room,) = (await ws.event())["rooms"]
    assert room["status"] == "Manual"
    assert [(c["what"], c["from"], c["to"]) for c in room["manual"]] == [
        ("Mode", "Auto", "Cool"),
        ("Fan", "Auto", "High"),
    ]


async def test_status_skips_the_moment_the_house_reloads(hass, house, ws):
    await ws("subscribe_status")
    await ws.event()
    await hass.config_entries.async_unload(house.entry_id)
    async_dispatcher_send(hass, SIGNAL_STATUS)
    await hass.config_entries.async_reload(house.entry_id)
    assert (await ws.event(timeout=1))["running"]


async def test_status_before_the_house_is_set_up(hass, no_house, ws):
    await ws("subscribe_status")
    assert await ws.event() == {"running": False, "rooms": []}


# --- Settings ---


async def test_settings_come_grouped_with_labels(hass, house, ws):
    config = (await ws("get_config"))["result"]
    assert config["house"]["outdoor_temperature"] == OUTDOOR
    assert config["house"]["settings"] == DEFAULTS
    assert [group["title"] for group in config["groups"]] == [
        "Your AC",
        "Comfort",
        "People",
        "Weather",
        "Advanced",
    ]
    assert config["groups"][4]["collapsed"]
    assert config["groups"][3]["description"] == (
        "People get used to the season, so what feels right shifts with the weather."
        " On hot days the fan helps too."
    )
    settings = {s["key"]: s for group in config["groups"] for s in group["settings"]}
    assert settings["near_side"]["label"] == "Cool or heat when off by"
    assert settings["near_side"]["unit"] == "°C"
    assert settings["activity"]["kind"] == "choice"
    assert settings["activity"]["options"][0] == {"value": 0.8, "label": "Sleeping"}
    assert settings["switch_wait"]["unit"] == "min"
    assert settings["switch_wait"]["help"].startswith("Protects the AC.")
    # The AC's range: one row, its two ends set apart, with more help behind a "?".
    assert [s["key"] for s in config["groups"][0]["settings"]] == [
        "target_min",
        "target_max",
    ]
    assert settings["target_min"]["row_with"] == "target_max"
    assert settings["target_min"]["row_label"] == "Temperature range"
    assert settings["target_min"]["more"][1].startswith("Lowest: set the AC to Cool")
    assert settings["target_max"]["row_with"] == ""
    # Hidden while their switch is off, since they do nothing then.
    assert settings["hot_outside_by"]["shown_when"] == "hot_outside_fan"
    assert settings["shift_cap"]["shown_when"] == "outdoor_shift"
    assert settings["hot_outside_fan"]["shown_when"] == ""
    (room,) = config["rooms"]
    assert room["name"] == "Living room"
    assert room["blows_on_people"] is False
    assert room["fan_speeds"] == {
        "quiet": None,
        "low": "low",
        "medium": "medium",
        "high": "high",
        "turbo": None,
    }
    assert config["fan_speeds"][0] == {"value": "quiet", "label": "Quiet"}


async def test_settings_show_in_fahrenheit_for_a_fahrenheit_house(hass, fake_ac, ws):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await setup_entry(
        hass,
        make_entry(
            rooms=[room_data(overrides={"near_side": 1.0, "top_air_speed": 0.3})]
        ),
    )
    config = (await ws("get_config"))["result"]
    assert config["house"]["settings"]["near_side"] == pytest.approx(0.9)
    (room,) = config["rooms"]
    assert room["overrides"] == {"near_side": pytest.approx(1.8)}
    assert room["blows_on_people"] is True


async def test_fahrenheit_settings_step_in_round_fahrenheit_numbers(hass, fake_ac, ws):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await setup_entry(hass, make_entry(rooms=[]))
    config = (await ws("get_config"))["result"]
    settings = {s["key"]: s for group in config["groups"] for s in group["settings"]}
    assert (settings["target_min"]["min"], settings["target_min"]["max"]) == (40, 95)
    assert settings["target_min"]["step"] == 1
    assert settings["near_side"]["step"] == 0.5
    assert settings["shift_strength"]["step"] == 0.01  # not a temperature
    assert settings["switch_wait"]["max"] == 60


async def test_fahrenheit_settings_are_checked_in_fahrenheit(hass, house, ws):
    hass.config.units = US_CUSTOMARY_SYSTEM
    reply = await ws("save_house", settings={"target_max": 96})
    assert (
        reply["error"]["message"] == "Highest temperature: pick a number from 40 to 95."
    )
    assert (await ws("save_house", settings={"target_max": 95}))["success"]


async def test_saving_the_house(hass, house, ws):
    reply = await ws(
        "save_house",
        outdoor_temperature="weather.home",
        outdoor_humidity=None,
        settings={"near_side": 1, "outdoor_shift": False, "activity": 0.8},
    )
    assert reply["success"]
    assert house.data == {"outdoor_temperature": "weather.home"}
    assert house.options["near_side"] == 1
    assert house.options["outdoor_shift"] is False
    assert house.options["activity"] == 0.8
    assert house.options["switch_wait"] == DEFAULTS["switch_wait"]


async def test_house_settings_arrive_in_the_houses_units(hass, house, ws):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await ws(
        "save_house",
        settings={"target_min": 59, "near_side": 0.9, "shift_strength": 0.2},
    )
    assert house.options["target_min"] == pytest.approx(15)
    assert house.options["near_side"] == pytest.approx(0.5)
    assert house.options["shift_strength"] == 0.2  # not a temperature


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        (
            {"near_side": 9},
            "Cool or heat when off by: pick a number from 0.3 to 4.",
        ),
        (
            {"near_side": "lots"},
            "Cool or heat when off by: pick a number from 0.3 to 4.",
        ),
        ({"activity": 3}, "What people do here: pick one of the options."),
        ({"outdoor_shift": "maybe"}, "Adjust for the weather: turn it on or off."),
        ({"nonsense": 1}, "Unknown setting nonsense"),  # only a broken panel sends this
    ],
)
async def test_house_settings_are_checked(hass, house, ws, settings, message):
    reply = await ws("save_house", settings=settings)
    assert reply["error"]["code"] == "invalid"
    assert reply["error"]["message"] == message
    assert house.options == DEFAULTS


# --- Rooms ---


async def test_adding_a_room(hass, house, ws):
    reply = await ws(
        "save_room",
        name="Bedroom",
        ac=BEDROOM_AC,
        temperature_sensors=[TEMP],
        fan_speeds={"quiet": "Quiet", "low": None, "turbo": "powerful"},
        blows_on_people=True,
        overrides={"near_side": None, "activity": 0.8},
    )
    room = house.subentries[reply["result"]["room_id"]]
    assert room.title == "Bedroom"
    assert room.data == {
        "ac": BEDROOM_AC,
        "temperature_sensors": [TEMP],
        "humidity_sensors": [],
        "fan_speeds": {"Quiet": "quiet", "powerful": "turbo"},
        "overrides": {"activity": 0.8, "top_air_speed": 0.3},
    }


@pytest.mark.parametrize(
    "fields",
    [
        {"ac": BEDROOM_AC, "temperature_sensors": [TEMP]},
        {"name": "  ", "ac": BEDROOM_AC, "temperature_sensors": [TEMP]},
        {"name": "Bedroom", "ac": "", "temperature_sensors": [TEMP]},
        {"name": "Bedroom", "temperature_sensors": [TEMP]},
        {"name": "Bedroom", "ac": BEDROOM_AC, "temperature_sensors": []},
        {"name": "Bedroom", "ac": BEDROOM_AC},
    ],
)
async def test_a_room_needs_a_name_an_ac_and_a_temperature_sensor(
    hass, house, ws, fields
):
    reply = await ws("save_room", **fields)
    assert reply["error"] == {
        "code": "incomplete",
        "message": "Add a name, an AC and a temperature sensor to finish this room.",
    }
    assert len(house.subentries) == 1


async def test_a_room_follows_its_own_people_or_the_houses(hass, house, ws):
    fields = {"name": "Bedroom", "ac": BEDROOM_AC, "temperature_sensors": [TEMP]}
    reply = await ws("save_room", **fields, people=["person.anna"])
    room = house.subentries[reply["result"]["room_id"]]
    assert room.data["people"] == ["person.anna"]
    await ws("save_room", room_id=room.subentry_id, **fields, people=None)
    assert "people" not in house.subentries[room.subentry_id].data
    await ws("save_room", room_id=room.subentry_id, **fields, people=[])
    assert house.subentries[room.subentry_id].data["people"] == []
    config = (await ws("get_config"))["result"]
    assert [r["people"] for r in config["rooms"]] == [None, []]


async def test_saving_the_house_people(hass, house, ws):
    await ws("save_house", people=["person.anna", "person.ben"])
    assert house.data["people"] == ["person.anna", "person.ben"]
    config = (await ws("get_config"))["result"]
    assert config["house"]["people"] == ["person.anna", "person.ben"]
    await ws("save_house", outdoor_humidity=None)
    assert house.data["people"] == ["person.anna", "person.ben"]  # left as it was


async def test_a_room_name_is_trimmed(hass, house, ws):
    reply = await ws(
        "save_room", name=" Bedroom ", ac=BEDROOM_AC, temperature_sensors=[TEMP]
    )
    assert house.subentries[reply["result"]["room_id"]].title == "Bedroom"


async def test_an_ac_fan_speed_matches_one_local_warming_speed(hass, house, ws):
    reply = await ws(
        "save_room",
        name="Bedroom",
        ac=BEDROOM_AC,
        temperature_sensors=[TEMP],
        fan_speeds={"medium": "mid", "high": "mid"},
    )
    assert reply["error"]["code"] == "fan_speed_twice"


async def test_changing_a_room(hass, house, ws):
    reply = await ws(
        "save_room",
        room_id=room_id(house),
        name="Lounge",
        ac=AC,
        temperature_sensors=[TEMP],
        overrides={"top_air_speed": 0.3},  # only set by the question
    )
    assert reply["success"]
    room = house.subentries[room_id(house)]
    assert room.title == "Lounge"
    assert room.data["overrides"] == {}


async def test_an_ac_belongs_to_one_room(hass, house, ws):
    reply = await ws("save_room", name="Bedroom", ac=AC, temperature_sensors=[TEMP])
    assert reply["error"]["code"] == "ac_in_use"
    assert "Living room" in reply["error"]["message"]


async def test_room_overrides_are_checked(hass, house, ws):
    reply = await ws(
        "save_room",
        name="Bedroom",
        ac=BEDROOM_AC,
        temperature_sensors=[TEMP],
        overrides={"near_side": 9},
    )
    assert reply["error"]["code"] == "invalid"
    assert len(house.subentries) == 1


async def test_changing_a_room_that_was_removed(hass, house, ws):
    reply = await ws(
        "save_room", room_id="gone", name="X", ac=AC, temperature_sensors=[TEMP]
    )
    assert reply["error"]["code"] == "not_found"


async def test_removing_a_room(hass, house, ws):
    assert (await ws("remove_room", room_id=room_id(house)))["success"]
    assert not house.subentries
    reply = await ws("remove_room", room_id="gone")
    assert reply["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("command", "fields"),
    [
        ("get_config", {}),
        ("save_house", {}),
        ("save_room", {"name": "X", "ac": AC, "temperature_sensors": [TEMP]}),
        ("remove_room", {"room_id": "x"}),
    ],
)
async def test_commands_before_the_house_is_set_up(hass, no_house, ws, command, fields):
    reply = await ws(command, **fields)
    assert reply["error"]["code"] == "not_set_up"


# --- Events ---


async def test_room_events_list_a_rooms_history_newest_first(hass, house, ws):
    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 23})
    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 24})
    reply = await ws("room_events", room_id=room_id(house))
    events = reply["result"]["events"]
    assert [event["text"] for event in events[:2]] == [
        "Set to feel like 24°",
        "Set to feel like 23°",
    ]
    assert not reply["result"]["more"]
    older = await ws("room_events", room_id=room_id(house), before=events[0]["time"])
    assert older["result"]["events"][0] == events[1]


async def test_room_events_for_a_room_that_isnt_running(hass, no_house, ws):
    reply = await ws("room_events", room_id="gone")
    assert reply["error"]["message"] == (
        "That room isn't running. Try again in a moment."
    )


# --- The chart ---


async def test_room_chart_gives_a_rooms_history_to_draw(hass, house, ws):
    """No recorder in this test: the chart says there is nothing yet."""
    reply = await ws("room_chart", room_id=room_id(house), hours=6)
    chart = reply["result"]
    assert chart["end"] - chart["start"] == 6 * 3600 * 1000
    assert (chart["lines"], chart["running"]) == ([], [])
    assert chart["empty"].startswith("Nothing to show yet.")


async def test_room_chart_for_a_room_that_isnt_running(hass, no_house, ws):
    reply = await ws("room_chart", room_id="gone", hours=24)
    assert reply["error"]["message"] == (
        "That room isn't running. Try again in a moment."
    )


# --- AC fan speeds ---


async def test_a_new_acs_fan_speeds_are_guessed_from_their_names(hass, house, ws):
    hass.states.async_set(
        BEDROOM_AC,
        "cool",
        {"fan_modes": ["auto", "Quiet", "silent", "middle", "powerful"]},
    )
    reply = await ws("ac_fan_speeds", ac=BEDROOM_AC, room_id=room_id(house))
    assert reply["result"] == {
        "speeds": ["Quiet", "silent", "middle", "powerful"],
        "mapping": {
            "quiet": "Quiet",  # the first of two quiet speeds
            "low": None,
            "medium": None,
            "high": None,
            "turbo": "powerful",
        },
    }


async def test_a_rooms_own_ac_shows_its_saved_fan_speeds(hass, fake_ac, ws):
    rooms = [room_data(fan_speeds={"low": "quiet", "high": "high"})]
    entry = await setup_entry(hass, make_entry(rooms=rooms))
    reply = await ws("ac_fan_speeds", ac=AC, room_id=room_id(entry))
    assert reply["result"]["speeds"] == ["low", "medium", "high"]
    assert reply["result"]["mapping"] == {
        "quiet": "low",
        "low": None,
        "medium": None,
        "high": "high",
        "turbo": None,
    }


async def test_an_ac_without_fan_speeds(hass, no_house, ws):
    hass.states.async_set(BEDROOM_AC, "cool")
    assert (await ws("ac_fan_speeds", ac=BEDROOM_AC))["result"]["speeds"] == []
    assert (await ws("ac_fan_speeds", ac="climate.missing"))["result"]["speeds"] == []


# --- The panel ---


async def test_the_panel_is_in_the_sidebar_for_admins_while_the_house_runs(
    hass, house, hass_client
):
    from homeassistant.components.frontend import DATA_PANELS

    panel = hass.data[DATA_PANELS]["local-warming"]
    assert panel.require_admin
    assert panel.config_panel_domain == DOMAIN
    module = panel.config["_panel_custom"]["module_url"]
    # A changed panel or card file gets a new address, so browsers load it afresh.
    assert module.endswith(f"?v={frontend_fingerprint()}")
    client = await hass_client()
    response = await client.get(module.split("?")[0])
    assert response.status == 200
    await hass.config_entries.async_unload(house.entry_id)
    assert "local-warming" not in hass.data[DATA_PANELS]


# --- Saving settings checks every room ---


async def test_saving_house_settings_checks_every_room(hass, house, ws):
    before = only(house)
    assert (await ws("save_house", settings={"near_side": 1}))["success"]
    await hass.async_block_till_done()
    room = only(house)
    assert room is not before  # reloaded with the new settings
    assert room.settings["near_side"] == 1
    assert room.snapshot.room_temperature == 22  # checked as it started


async def test_saving_house_settings_with_nothing_changed_still_checks(hass, house, ws):
    room = only(house)
    checks = room.checks
    assert (await ws("save_house"))["success"]
    await hass.async_block_till_done()
    assert only(house) is room
    assert room.checks == checks + 1


async def test_saving_a_room_with_nothing_changed_still_checks(hass, house, ws):
    fields = {
        "room_id": room_id(house),
        "name": "Living room",
        "ac": AC,
        "temperature_sensors": [TEMP],
        "humidity_sensors": [HUMIDITY],
    }
    await ws("save_room", **fields)  # as the panel saves it
    await hass.async_block_till_done()
    room = only(house)
    checks = room.checks
    assert (await ws("save_room", **fields))["success"]
    await hass.async_block_till_done()
    assert only(house) is room
    assert room.checks == checks + 1


async def test_saving_a_changed_room_checks_it(hass, house, ws):
    before = only(house)
    reply = await ws(
        "save_room",
        room_id=before.room_id,
        name="Living room",
        ac=AC,
        temperature_sensors=[TEMP],
        overrides={"near_side": 1},
    )
    assert reply["success"]
    await hass.async_block_till_done()
    room = only(house)
    assert room is not before
    assert room.snapshot.room_temperature == 22  # checked as it started


# --- The room card on a dashboard ---

FRONTEND = Path(__file__).parents[1] / "custom_components/local_warming/frontend"
CARD = "local-warming-room-card.js"


def frontend_fingerprint() -> str:
    fingerprint = hashlib.sha256()
    for file in sorted(FRONTEND.glob("*.js")):
        fingerprint.update(file.read_bytes())
    return fingerprint.hexdigest()[:12]


async def test_a_card_gets_its_room_and_follows_changes(hass, house, ws):
    reply = await ws("subscribe_room", entity_id=THERMOSTAT)
    assert reply["success"]
    room = await ws.event()
    assert room["name"] == "Living room"
    assert room["status"] == "Heating soon"  # too cool, the AC still in cooling
    assert room["thermostat_entity"] == THERMOSTAT
    assert room["resume_entity"] == "button.living_room_local_warming_resume"
    assert room["switch_now_entity"] == "button.living_room_local_warming_switch_now"
    assert set(room) == {
        "room_id",
        "name",
        "state",
        "status",
        "in_control",
        "feels_like",
        "target",
        "humidity",
        "scale",
        "ac",
        "reason",
        "waiting",
        "away_soon",
        "manual",
        "thermostat_entity",
        "resume_entity",
        "switch_now_entity",
    }  # no log and no events: those are for admins, in the panel

    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 23})
    assert (await ws.event())["target"] == "23°"


async def test_a_card_works_for_someone_who_isnt_an_admin(
    hass, house, hass_ws_client, hass_read_only_access_token
):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/subscribe_room", "entity_id": THERMOSTAT}
    )
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["name"] == "Living room"


async def test_a_card_hears_nothing_while_its_room_stays_the_same(hass, house, ws):
    await ws("subscribe_room", entity_id=THERMOSTAT)
    await ws.event()
    async_dispatcher_send(hass, SIGNAL_STATUS)  # another room changed, say
    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 23})
    assert (await ws.event())["target"] == "23°"  # the next thing it hears


async def test_a_card_skips_the_moment_the_house_reloads(hass, house, ws):
    await ws("subscribe_room", entity_id=THERMOSTAT)
    await ws.event()
    await hass.config_entries.async_unload(house.entry_id)
    async_dispatcher_send(hass, SIGNAL_STATUS)
    await hass.config_entries.async_reload(house.entry_id)
    await call(hass, "set_temperature", **{ATTR_TEMPERATURE: 23})
    assert (await ws.event(timeout=1))["target"] == "23°"


async def test_a_card_for_something_that_isnt_a_room(hass, house, ws):
    reply = await ws("subscribe_room", entity_id="climate.fake_ac")
    assert reply["error"]["code"] == "not_found"
    assert reply["error"]["message"] == "Pick a room's Local Warming thermostat."


async def test_the_card_is_loaded_on_every_dashboard_while_the_house_runs(
    hass, fake_ac, hass_client
):
    # Home Assistant's frontend, which the tests otherwise run without.
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda change, url: None, [])
    house = await setup_entry(hass, make_entry())
    (url,) = hass.data[DATA_EXTRA_MODULE_URL].urls
    # A changed card or panel gets a new address, so browsers load it afresh.
    assert url == f"/local_warming_panel/{CARD}?v={frontend_fingerprint()}"
    client = await hass_client()
    assert (await client.get(url.split("?")[0])).status == 200
    await hass.config_entries.async_unload(house.entry_id)
    assert not hass.data[DATA_EXTRA_MODULE_URL].urls


# --- What can't be saved, to protect the AC ---


@pytest.mark.parametrize(
    "fields",
    [
        {"ac": "switch.heater"},
        {"temperature_sensors": ["climate.bedroom_ac"]},
        {"humidity_sensors": ["light.lamp"]},
        {"people": ["sensor.someone"]},
    ],
)
async def test_a_room_takes_only_the_right_kind_of_entity(hass, house, ws, fields):
    room = {"name": "Bedroom", "ac": BEDROOM_AC, "temperature_sensors": [TEMP]}
    reply = await ws("save_room", **(room | fields))
    assert reply["error"]["code"] == "invalid_format"
    assert len(house.subentries) == 1


async def test_a_local_warming_thermostat_cant_be_a_rooms_ac(hass, house, ws):
    reply = await ws(
        "save_room", name="Bedroom", ac=THERMOSTAT, temperature_sensors=[TEMP]
    )
    assert reply["error"] == {
        "code": "not_an_ac",
        "message": "Pick the AC itself, not a Local Warming thermostat.",
    }
    assert len(house.subentries) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"outdoor_temperature": "climate.fake_ac"},
        {"outdoor_humidity": "light.lamp"},
        {"people": ["sensor.someone"]},
    ],
)
async def test_the_house_takes_only_the_right_kind_of_entity(hass, house, ws, fields):
    reply = await ws("save_house", **fields)
    assert reply["error"]["code"] == "invalid_format"


RANGE = "Temperature range: make the lowest less than the highest."


@pytest.mark.parametrize("settings", [{"target_min": 28}, {"target_max": 16}])
async def test_the_houses_lowest_temperature_stays_below_its_highest(
    hass, house, ws, settings
):
    reply = await ws("save_house", settings=settings)
    assert reply["error"] == {"code": "invalid", "message": RANGE}
    assert house.options == DEFAULTS


async def test_a_rooms_own_range_stays_the_right_way_round(hass, house, ws):
    room = {"room_id": room_id(house), "name": "Living room", "ac": AC}
    room["temperature_sensors"] = [TEMP]
    reply = await ws("save_room", **room, overrides={"target_min": 29})
    assert reply["error"] == {"code": "invalid", "message": RANGE}
    assert (await ws("save_room", **room, overrides={"target_max": 20}))["success"]
    # The house's lowest can't now pass the room's own highest.
    reply = await ws("save_house", settings={"target_min": 21})
    assert reply["error"] == {
        "code": "invalid",
        "message": "Temperature range: Living room has its own, which this would "
        "cross. Change that room's first.",
    }


@pytest.mark.parametrize(
    ("command", "fields"),
    [
        ("subscribe_status", {}),
        ("get_config", {}),
        ("save_house", {}),
        ("save_room", {"name": "X", "ac": BEDROOM_AC, "temperature_sensors": [TEMP]}),
        ("remove_room", {"room_id": "any"}),
        ("room_events", {"room_id": "any"}),
        ("room_chart", {"room_id": "any", "hours": 24}),
        ("ac_fan_speeds", {"ac": AC}),
    ],
)
async def test_the_panels_commands_are_for_admins_only(
    hass, house, hass_ws_client, hass_read_only_access_token, command, fields
):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **fields})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    assert len(house.subentries) == 1
