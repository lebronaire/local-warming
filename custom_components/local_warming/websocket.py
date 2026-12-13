"""The commands the panel calls.

Every command is for admins only. The panel only displays and sends: checks, unit
conversion and plain words happen here.
"""

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import words
from .chart import SPANS, room_chart
from .comfort import FAN_SPEEDS
from .const import (
    AIR_SPEED_BLOWING_ON_PEOPLE,
    CONF_AC,
    CONF_FAN_SPEEDS,
    CONF_HUMIDITY_SENSORS,
    CONF_OUTDOOR_HUMIDITY,
    CONF_OUTDOOR_TEMPERATURE,
    CONF_OVERRIDES,
    CONF_PEOPLE,
    CONF_TEMPERATURE_SENSORS,
    DEFAULTS,
    DOMAIN,
    FAN_NAME_GUESSES,
    SETTINGS,
    SETTINGS_BY_KEY,
    SIGNAL_STATUS,
    SUBENTRY_ROOM,
    Kind,
    Setting,
    resolve_settings,
)
from .status import room_card, room_events, room_status
from .units import from_display, limits, to_display

FAN_AUTO = "auto"
# Each settings card: key, title, what it is for, and whether it starts collapsed.
GROUPS = (
    (
        "ac",
        "Your AC",
        "What the AC can really do. Local Warming keeps to it.",
        False,
    ),
    (
        "comfort",
        "Comfort",
        "Tells Local Warming what feels right, so it knows when a room needs changing.",
        False,
    ),
    (
        "people",
        "People",
        "Rooms turn off when all their people are away, and back to Auto when one gets home.",
        False,
    ),
    (
        "outdoor",
        "Weather",
        "People get used to the season, so what feels right shifts with the weather. On hot days the fan helps too.",
        False,
    ),
    (
        "advanced",
        "Advanced",
        "Fine tuning. The defaults suit most homes.",
        True,
    ),
)
# Rooms set this one with "The AC blows on where people sit" in their fan speeds card.
ROOM_ONLY_BY_QUESTION = "top_air_speed"
UNITS = {Kind.MINUTES: "min"}
# What each picker takes. The panel offers only these; checked here too, so nothing
# else can be saved as a room's AC or sensor.
SENSORS = cv.entities_domain("sensor")
PEOPLE = cv.entities_domain("person")
OUTDOOR_SOURCE = cv.entity_domain(["sensor", "weather"])
RANGE_WRONG_WAY = "Temperature range: make the lowest less than the highest."


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in (
        ws_subscribe_status,
        ws_subscribe_room,
        ws_get_config,
        ws_save_house,
        ws_save_room,
        ws_remove_room,
        ws_room_events,
        ws_room_chart,
        ws_ac_fan_speeds,
    ):
        websocket_api.async_register_command(hass, command)


def _entry(hass: HomeAssistant) -> ConfigEntry | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0] if entries else None


def _check_rooms(entry: ConfigEntry) -> None:
    """Every save ends in a check of every room.

    A save that changed something reloads the house, which checks each room as it
    starts. This is for a save that changed nothing.
    """
    for room in entry.runtime_data.rooms.values():
        room.schedule_check("settings saved")


def _no_house(connection: websocket_api.ActiveConnection, msg_id: int) -> None:
    connection.send_error(
        msg_id, "not_set_up", "Local Warming isn't running right now."
    )


# --- Status ---


def _status(hass: HomeAssistant) -> dict[str, Any]:
    entry = _entry(hass)
    if entry is None:
        return {"running": False, "rooms": []}
    rooms = entry.runtime_data.rooms.values()
    return {"running": True, "rooms": [room_status(hass, room) for room in rooms]}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe_status"})
@callback
def ws_subscribe_status(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """The house and every room now, then again whenever something changes."""

    @callback
    def send(*, first: bool = False) -> None:
        status = _status(hass)
        if not status["running"] and not first:
            return  # reloading after a settings change; the rooms send again once back
        connection.send_message(websocket_api.event_message(msg["id"], status))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_STATUS, send
    )
    connection.send_result(msg["id"])
    send(first=True)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/subscribe_room", vol.Required("entity_id"): str}
)
@callback
def ws_subscribe_room(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """One room for its card on a dashboard, then again whenever the card would change.

    For every account, not only admins: the card shows what the room's thermostat
    already does, and changes go through the room's entities."""
    thermostat = er.async_get(hass).async_get(msg["entity_id"])
    entry = _entry(hass)
    room_id = (thermostat.unique_id if thermostat else "").removesuffix("_thermostat")
    if entry is None or room_id not in entry.runtime_data.rooms:
        connection.send_error(
            msg["id"], "not_found", "Pick a room's Local Warming thermostat."
        )
        return
    sent = None

    @callback
    def send() -> None:
        nonlocal sent
        entry = _entry(hass)
        room = entry.runtime_data.rooms.get(room_id) if entry else None
        if room is None:
            return  # reloading after a settings change; the room sends again once back
        card = room_card(hass, room)
        if card != sent:  # other rooms' changes aren't this card's
            sent = card
            connection.send_message(websocket_api.event_message(msg["id"], card))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_STATUS, send
    )
    connection.send_result(msg["id"])
    send()


# --- Settings ---


def _setting_info(hass: HomeAssistant, setting: Setting) -> dict[str, Any]:
    unit = UNITS.get(setting.kind)
    if setting.kind in (Kind.TEMPERATURE, Kind.DELTA):
        unit = hass.config.units.temperature_unit
    minimum, maximum, step = limits(hass, setting)
    return {
        "key": setting.key,
        "label": setting.label,
        "help": setting.help,
        "kind": setting.kind.value,
        "options": [{"value": value, "label": name} for value, name in setting.options],
        "min": minimum,
        "max": maximum,
        "step": step,
        "unit": unit,
        "row_with": setting.row_with,
        "row_label": setting.row_label,
        "more": list(setting.more),
        "shown_when": setting.shown_when,
    }


def _display(hass: HomeAssistant, values: dict[str, Any]) -> dict[str, Any]:
    return {
        key: to_display(hass, SETTINGS_BY_KEY[key], value)
        for key, value in values.items()
        if key in SETTINGS_BY_KEY
    }


def _room_config(hass: HomeAssistant, room: ConfigSubentry) -> dict[str, Any]:
    overrides = dict(room.data[CONF_OVERRIDES])
    blows = overrides.pop(ROOM_ONLY_BY_QUESTION, None) is not None
    return {
        "room_id": room.subentry_id,
        "name": room.title,
        "ac": room.data[CONF_AC],
        "temperature_sensors": room.data[CONF_TEMPERATURE_SENSORS],
        "humidity_sensors": room.data[CONF_HUMIDITY_SENSORS],
        "fan_speeds": _by_local_warming_speed(room.data.get(CONF_FAN_SPEEDS, {})),
        # None: the house's people.
        CONF_PEOPLE: room.data.get(CONF_PEOPLE),
        "blows_on_people": blows,
        "overrides": _display(hass, overrides),
    }


def _by_local_warming_speed(mapping: dict[str, str]) -> dict[str, str | None]:
    """A room's stored mapping (AC speed → Local Warming speed), turned around the way
    the panel shows it: each Local Warming speed and the AC speed that matches it."""
    matched = {lw_speed: ac_speed for ac_speed, lw_speed in mapping.items()}
    return {speed: matched.get(speed) for speed in FAN_SPEEDS}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get_config"})
@callback
def ws_get_config(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Everything the settings cards show, grouped the way they show it."""
    entry = _entry(hass)
    if entry is None:
        _no_house(connection, msg["id"])
        return
    connection.send_result(
        msg["id"],
        {
            "house": {
                CONF_OUTDOOR_TEMPERATURE: entry.data.get(CONF_OUTDOOR_TEMPERATURE),
                CONF_OUTDOOR_HUMIDITY: entry.data.get(CONF_OUTDOOR_HUMIDITY),
                CONF_PEOPLE: entry.data.get(CONF_PEOPLE, []),
                "settings": _display(hass, DEFAULTS | dict(entry.options)),
            },
            "groups": [
                {
                    "key": key,
                    "title": title,
                    "description": description,
                    "collapsed": collapsed,
                    "settings": [
                        _setting_info(hass, setting)
                        for setting in SETTINGS
                        if setting.group == key
                    ],
                }
                for key, title, description, collapsed in GROUPS
            ],
            "room_only_by_question": [ROOM_ONLY_BY_QUESTION],
            "fan_speeds": [
                {"value": value, "label": words.FAN_SPEED_NAMES[value]}
                for value in FAN_SPEEDS
            ],
            "rooms": [
                _room_config(hass, room)
                for room in entry.get_subentries_of_type(SUBENTRY_ROOM)
            ],
        },
    )


def _settings_from_display(
    hass: HomeAssistant, values: dict[str, Any]
) -> dict[str, Any]:
    """Check each value against its setting and convert it to stored units."""
    stored = {}
    for key, value in values.items():
        setting = SETTINGS_BY_KEY.get(key)
        if setting is None:
            raise vol.Invalid(f"Unknown setting {key}")
        if setting.kind is Kind.SWITCH:
            try:
                stored[key] = cv.boolean(value)
            except vol.Invalid:
                raise vol.Invalid(f"{setting.label}: turn it on or off.") from None
            continue
        if setting.kind is Kind.CHOICE:
            if value not in [option for option, _ in setting.options]:
                raise vol.Invalid(f"{setting.label}: pick one of the options.")
            stored[key] = value
            continue
        minimum, maximum, _ = limits(hass, setting)
        try:
            number = float(value)
        except TypeError, ValueError:
            number = None
        if number is None or not minimum <= number <= maximum:
            raise vol.Invalid(
                f"{setting.label}: pick a number from {minimum:g} to {maximum:g}."
            )
        stored[key] = from_display(hass, setting, number)
    return stored


def _check_range(house: dict[str, Any], rooms: list[ConfigSubentry]) -> None:
    """The lowest temperature below the highest, for the house and each room's own.

    The other way round, the AC would be pinned to one setpoint whatever the room did.
    """
    if house["target_min"] >= house["target_max"]:
        raise vol.Invalid(RANGE_WRONG_WAY)
    for room in rooms:
        settings = resolve_settings(house, room.data[CONF_OVERRIDES])
        if settings["target_min"] >= settings["target_max"]:
            raise vol.Invalid(
                f"Temperature range: {room.title} has its own, which this would "
                "cross. Change that room's first."
            )


def _invalid(
    connection: websocket_api.ActiveConnection, msg_id: int, err: vol.Invalid
) -> None:
    connection.send_error(msg_id, "invalid", str(err.msg))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_house",
        vol.Optional(CONF_OUTDOOR_TEMPERATURE): vol.Any(None, OUTDOOR_SOURCE),
        vol.Optional(CONF_OUTDOOR_HUMIDITY): vol.Any(None, OUTDOOR_SOURCE),
        vol.Optional(CONF_PEOPLE): PEOPLE,
        vol.Optional("settings", default={}): dict,
    }
)
@callback
def ws_save_house(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    entry = _entry(hass)
    if entry is None:
        _no_house(connection, msg["id"])
        return
    try:
        options = DEFAULTS | dict(entry.options)
        options |= _settings_from_display(hass, msg["settings"])
        _check_range(options, entry.get_subentries_of_type(SUBENTRY_ROOM))
    except vol.Invalid as err:
        _invalid(connection, msg["id"], err)
        return
    data = dict(entry.data)
    for key in (CONF_OUTDOOR_TEMPERATURE, CONF_OUTDOOR_HUMIDITY, CONF_PEOPLE):
        if key in msg:
            data[key] = msg[key]
    changed = hass.config_entries.async_update_entry(
        entry,
        data={key: value for key, value in data.items() if value is not None},
        options=options,
    )
    if not changed:
        _check_rooms(entry)
    connection.send_result(msg["id"])


# --- Rooms ---


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_room",
        vol.Optional("room_id"): str,
        # Checked in the handler, so a half-filled form gets a plain message.
        vol.Optional("name", default=""): vol.All(str, vol.Strip),
        vol.Optional(CONF_AC, default=""): vol.Any("", cv.entity_domain("climate")),
        vol.Optional(CONF_TEMPERATURE_SENSORS, default=[]): SENSORS,
        vol.Optional(CONF_HUMIDITY_SENSORS, default=[]): SENSORS,
        # Each Local Warming speed and the AC speed that matches it, if any.
        vol.Optional(CONF_FAN_SPEEDS, default={}): {
            vol.In(FAN_SPEEDS): vol.Any(None, str)
        },
        vol.Optional("blows_on_people", default=False): bool,
        # None: follow the house's people.
        vol.Optional(CONF_PEOPLE): vol.Any(None, PEOPLE),
        vol.Optional("overrides", default={}): dict,
    }
)
@callback
def ws_save_room(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Add a room, or change one when room_id is given."""
    entry = _entry(hass)
    if entry is None:
        _no_house(connection, msg["id"])
        return
    if not (msg["name"] and msg[CONF_AC] and msg[CONF_TEMPERATURE_SENSORS]):
        connection.send_error(
            msg["id"],
            "incomplete",
            "Add a name, an AC and a temperature sensor to finish this room.",
        )
        return
    room_id = msg.get("room_id")
    if room_id is not None and room_id not in entry.subentries:
        connection.send_error(msg["id"], "not_found", "That room has been removed.")
        return
    ac = er.async_get(hass).async_get(msg[CONF_AC])
    if ac is not None and ac.platform == DOMAIN:
        # A room running another room's thermostat, or its own, would never settle.
        connection.send_error(
            msg["id"],
            "not_an_ac",
            "Pick the AC itself, not a Local Warming thermostat.",
        )
        return
    for other in entry.get_subentries_of_type(SUBENTRY_ROOM):
        if other.subentry_id != room_id and other.data[CONF_AC] == msg[CONF_AC]:
            connection.send_error(
                msg["id"], "ac_in_use", f"That AC is already in {other.title}."
            )
            return
    ac_speeds = [speed for speed in msg[CONF_FAN_SPEEDS].values() if speed]
    if len(ac_speeds) != len(set(ac_speeds)):
        connection.send_error(
            msg["id"],
            "fan_speed_twice",
            "Each AC speed can go with one Local Warming speed.",
        )
        return
    overrides = {
        key: value
        for key, value in msg["overrides"].items()
        if value is not None and key != ROOM_ONLY_BY_QUESTION
    }
    try:
        overrides = _settings_from_display(hass, overrides)
        settings = resolve_settings(dict(entry.options), overrides)
        if settings["target_min"] >= settings["target_max"]:
            raise vol.Invalid(RANGE_WRONG_WAY)
    except vol.Invalid as err:
        _invalid(connection, msg["id"], err)
        return
    if msg["blows_on_people"]:
        overrides[ROOM_ONLY_BY_QUESTION] = AIR_SPEED_BLOWING_ON_PEOPLE
    data = {
        CONF_AC: msg[CONF_AC],
        CONF_TEMPERATURE_SENSORS: msg[CONF_TEMPERATURE_SENSORS],
        CONF_HUMIDITY_SENSORS: msg[CONF_HUMIDITY_SENSORS],
        CONF_FAN_SPEEDS: {
            ac_speed: lw_speed
            for lw_speed, ac_speed in msg[CONF_FAN_SPEEDS].items()
            if ac_speed
        },
        CONF_OVERRIDES: overrides,
    }
    if msg.get(CONF_PEOPLE) is not None:
        data[CONF_PEOPLE] = msg[CONF_PEOPLE]
    if room_id is None:
        room = ConfigSubentry(
            data=data, subentry_type=SUBENTRY_ROOM, title=msg["name"], unique_id=None
        )
        hass.config_entries.async_add_subentry(entry, room)
        room_id = room.subentry_id
    elif not hass.config_entries.async_update_subentry(
        entry, entry.subentries[room_id], data=data, title=msg["name"]
    ):
        _check_rooms(entry)
    connection.send_result(msg["id"], {"room_id": room_id})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/remove_room", vol.Required("room_id"): str}
)
@callback
def ws_remove_room(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Remove a room; its history goes with it."""
    entry = _entry(hass)
    if entry is None:
        _no_house(connection, msg["id"])
        return
    if msg["room_id"] not in entry.subentries:
        connection.send_error(msg["id"], "not_found", "That room has been removed.")
        return
    hass.config_entries.async_remove_subentry(entry, msg["room_id"])
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/room_events",
        vol.Required("room_id"): str,
        vol.Optional("before"): str,
    }
)
@callback
def ws_room_events(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """A page of a room's Events, for its Events tab."""
    entry = _entry(hass)
    room = entry.runtime_data.rooms.get(msg["room_id"]) if entry else None
    if room is None:
        connection.send_error(
            msg["id"], "not_found", "That room isn't running. Try again in a moment."
        )
        return
    connection.send_result(msg["id"], room_events(hass, room, msg.get("before")))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/room_chart",
        vol.Required("room_id"): str,
        vol.Required("hours"): vol.In(SPANS),
    }
)
@websocket_api.async_response
async def ws_room_chart(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """A room's history chart, for its Overview tab."""
    entry = _entry(hass)
    room = entry.runtime_data.rooms.get(msg["room_id"]) if entry else None
    if room is None:
        connection.send_error(
            msg["id"], "not_found", "That room isn't running. Try again in a moment."
        )
        return
    connection.send_result(msg["id"], await room_chart(hass, room, msg["hours"]))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/ac_fan_speeds",
        vol.Required(CONF_AC): cv.entity_id,
        vol.Optional("room_id"): str,
    }
)
@callback
def ws_ac_fan_speeds(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """The AC's fan speeds, and the one matching each Local Warming speed.

    For the room's own AC, its saved mapping; otherwise a guess from each name.
    """
    entry = _entry(hass)
    room = entry.subentries.get(msg.get("room_id", "")) if entry else None
    ac = hass.states.get(msg[CONF_AC])
    speeds = [
        speed
        for speed in (ac.attributes.get("fan_modes") or [] if ac else [])
        if speed != FAN_AUTO
    ]
    if room is not None and room.data[CONF_AC] == msg[CONF_AC]:
        mapping = room.data.get(CONF_FAN_SPEEDS, {})
    else:
        mapping = {}
        for speed in reversed(speeds):  # the first AC speed wins a guess
            guess = FAN_NAME_GUESSES.get(speed.lower())
            if guess:
                mapping[speed] = guess
    connection.send_result(
        msg["id"], {"speeds": speeds, "mapping": _by_local_warming_speed(mapping)}
    )
