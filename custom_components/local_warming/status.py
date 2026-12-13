"""What Local Warming is doing, for the panel."""

from typing import Any

from homeassistant.components.climate import ATTR_FAN_MODE, ATTR_HVAC_MODES
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

from . import words
from .const import DOMAIN
from .room import FAN_AUTO, RoomRunner
from .units import difference, temperature

RECENT_CHANGES = 5  # on a room's Overview
EVENTS_PAGE = 50  # on its Events tab, at a time
SCALE_SPAN = 8.0  # °C across the range bar, centred on the target
AC_MODES = ("cool", "heat", "fan_only")


def signed(hass: HomeAssistant, value: float) -> str:
    """A difference with its sign: +0.1°, -0.3°, 0°."""
    text = difference(hass, value)
    return f"+{text}" if round(value, 1) > 0 else text


def room_status(hass: HomeAssistant, room: RoomRunner) -> dict:
    ac = room.ac_state
    attributes = ac.attributes if ac else {}
    ac_fan = attributes.get(ATTR_FAN_MODE)
    return {
        "room_id": room.room_id,
        "name": room.name,
        "state": (state := room_state(room)),
        "status": words.STATUS[state],
        "in_control": room.in_control,
        "control_entity": room_entity(hass, room, "switch", "control"),
        "thermostat_entity": room_entity(hass, room, "climate", "thermostat"),
        "resume_entity": room_entity(hass, room, "button", "resume"),
        "switch_now_entity": room_entity(hass, room, "button", "switch_now"),
        "feels_like": temperature(hass, room.feels_like),
        "room_temperature": temperature(hass, room.room_temperature),
        "target": temperature(hass, room.target),
        "humidity": None if room.humidity is None else f"{round(room.humidity):g}%",
        "scale": _scale(room) if room.in_control else None,
        "weather": _weather(hass, room),
        "ac_device": _ac_device(hass, room),
        "ac": {
            "available": room.ac_available,
            "mode": ac.state if room.ac_available else None,
            "mode_name": words.mode_name(ac.state) if room.ac_available else None,
            "setpoint": temperature(hass, attributes.get(ATTR_TEMPERATURE)),
            "fan": None if ac_fan is None else fan_name(room, ac_fan),
        },
        "reason": reason(hass, room),
        "waiting": _waiting(room),
        "away_soon": _away_soon(room),
        "manual": manual_changes(room),
        "recent": [
            event(hass, record)
            for record in reversed(room.history.records[-RECENT_CHANGES:])
        ],
    }


# What a dashboard's room card shows. No events: those are the panel's.
CARD_KEYS = (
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
)


def room_card(hass: HomeAssistant, room: RoomRunner) -> dict:
    """A room for its card on a dashboard, for every account."""
    status = room_status(hass, room)
    return {key: status[key] for key in CARD_KEYS}


def _weather(hass: HomeAssistant, room: RoomRunner) -> dict[str, str] | None:
    """The recent outdoor average and how it changes how the room feels; None when
    Local Warming doesn't use the weather or has no average yet."""
    average = room.house.running_average
    if not room.settings["outdoor_shift"] or average is None:
        return None
    shift = round(room.shift, 1)
    kind = "none" if shift == 0 else "cooler" if shift > 0 else "warmer"
    effect = words.WEATHER_EFFECT[kind].format(difference=difference(hass, abs(shift)))
    return {"average": temperature(hass, average), "effect": effect}


def _ac_device(hass: HomeAssistant, room: RoomRunner) -> dict[str, Any] | None:
    """The device of the AC the room runs, as Home Assistant's Device info card shows
    it: its name, model, maker, firmware and the integration it comes from."""
    entity = er.async_get(hass).async_get(room.ac_id)
    device = (
        dr.async_get(hass).async_get(entity.device_id)
        if entity and entity.device_id
        else None
    )
    if device is None:
        return None
    try:
        integration = async_get_loaded_integration(hass, entity.platform).name
    except IntegrationNotLoaded:
        integration = entity.platform
    return {
        "id": device.id,
        "name": device.name_by_user or device.name or room.ac_id,
        "model": device.model,
        "manufacturer": device.manufacturer,
        "firmware": device.sw_version,
        "integration": {"domain": entity.platform, "name": integration},
    }


def room_entity(
    hass: HomeAssistant, room: RoomRunner, domain: str, key: str
) -> str | None:
    """One of the room's own entities, by the name Home Assistant knows it by."""
    return er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{room.room_id}_{key}"
    )


def reason(hass: HomeAssistant, room: RoomRunner) -> str | None:
    """Why the AC is doing what it is, for a room running in Auto.

    Worked out by the check that decided what the AC should do. Only under the
    status it explains: every other status says why by itself.
    """
    decision = room.decision
    if (
        decision is None
        or decision.reason is None
        or words.REASON_STATES[decision.reason] != room_state(room)
    ):
        return None
    comfortable = room.comfortable
    modes = room.ac_state.attributes.get(ATTR_HVAC_MODES, [])
    starts = {
        "cool": room.target + comfortable.cool_over,
        "heat": room.target - comfortable.heat_under,
    }
    return words.reason(
        decision.reason,
        temperature(hass, room.target),
        {
            mode: temperature(hass, start)
            for mode, start in starts.items()
            if mode in modes
        },
    )


def _waiting(room: RoomRunner) -> dict[str, str] | None:
    """The wait between heating and cooling: what to say and when it ends."""
    decision = room.decision
    if decision is None or decision.waiting_for is None:
        return None
    return {
        "text": words.WAITS[decision.waiting_for],
        "until": decision.switch_at.isoformat(),
    }


def _away_soon(room: RoomRunner) -> dict[str, str] | None:
    """Everyone has left: what to say and when the room goes Away."""
    if room.away_at is None:
        return None
    return {"text": words.AWAY_SOON, "until": room.away_at.isoformat()}


def room_events(
    hass: HomeAssistant, room: RoomRunner, before: str | None = None
) -> dict[str, Any]:
    """A page of the room's changes, newest first, older than before; and whether there are more."""
    records = room.history.records
    if before is not None:
        records = [record for record in records if record["time"] < before]
    page = records[-EVENTS_PAGE:]
    return {
        "events": [
            event(hass, record) | {"details": _details(hass, room, record)}
            for record in reversed(page)
        ],
        "more": len(records) > len(page),
    }


def _details(
    hass: HomeAssistant, room: RoomRunner, record: dict[str, Any]
) -> dict[str, str | None]:
    """What the room, outside and the AC were doing at the change, for the Events table.

    Anything not known then, such as a sensor with no reading, is None.
    """
    before = record.get("target_before", record["target_after"])
    after = temperature(hass, record["target_after"])
    shift = record.get("outdoor_shift")
    ac_mode = record.get("ac_mode")
    ac = None
    if ac_mode is not None:
        said = [words.mode_name(ac_mode)]
        if (setpoint := record.get("ac_setpoint")) is not None:
            said.append(temperature(hass, setpoint))
        if (fan := record.get("ac_fan_speed")) is not None:
            said.append(f"fan {fan_name(room, fan)}")
        ac = ", ".join(said)
    return {
        "target": after
        if before == record["target_after"]
        else f"{temperature(hass, before)} → {after}",
        "feels_like": temperature(hass, record.get("feels_like")),
        "room_temperature": temperature(hass, record.get("room_temperature")),
        "humidity": _percent(record.get("humidity")),
        "outdoor": temperature(hass, record.get("outdoor_temperature")),
        "outdoor_humidity": _percent(record.get("outdoor_humidity")),
        "running_average": temperature(hass, record.get("running_average")),
        "shift": None if shift is None else signed(hass, shift),
        "mode": words.mode_name(record["mode"]),
        "fan": fan_name(room, record["fan_mode"]),
        "ac": ac,
    }


def _percent(value: float | None) -> str | None:
    return None if value is None else f"{round(value):g}%"


def event(hass: HomeAssistant, record: dict[str, Any]) -> dict[str, Any]:
    """One change in the room's history, as Events shows it."""
    return {
        "time": record["time"],
        "text": _capitalised(
            words.describe_change(
                record | {"direct": False},
                temperature(hass, record["target_after"]),
            )
        ),
        "by": _by(record),
        "icon": _icon(record),
        **_who(hass, record.get("user_id")),
    }


def room_state(room: RoomRunner) -> str:
    """What is happening in the room, in one word: the panel's pill and the status sensor.

    Says what the AC is doing, never whether it feels right: feels-like and the
    comfortable range show that. An AC resting in Auto is Idle, so Off always means
    the room is Off.
    """
    if not room.in_control:
        return "normal_ac"
    if not room.ac_available:
        return "offline"
    if room.safety_stop_at is not None:
        return "stopped"
    if room.mode == "off":
        return "off"
    if room.away:
        return "away"
    if room.no_reading:
        return "no_reading"
    if room.manual:
        return "manual"
    if room.decision and room.decision.waiting_for:
        # What is coming, not the mode the AC is still in.
        return f"{room.decision.waiting_for}_soon"
    if room.ac_state.state in AC_MODES:
        return room.ac_state.state
    return "idle"


def _scale(room: RoomRunner) -> dict[str, float] | None:
    """Where feels-like and the comfortable range sit on the bar, in percent."""
    comfortable = room.comfortable
    if comfortable is None or room.target is None:
        return None

    def place(value: float) -> float:
        offset = (value - room.target) / SCALE_SPAN * 100
        return round(min(100.0, max(0.0, 50 + offset)), 1)

    return {
        "feels_like": place(room.feels_like),
        "from": place(room.target - comfortable.heat_under),
        "to": place(room.target + comfortable.cool_over),
    }


def fan_name(room: RoomRunner, speed: str) -> str:
    """An AC fan speed by the Local Warming speed it is matched to, where it is."""
    if speed == FAN_AUTO:
        return "Auto"
    mapped = room.fan_mapping.get(speed)
    return words.FAN_SPEED_NAMES[mapped] if mapped else speed


def manual_changes(room: RoomRunner) -> list[dict[str, Any]]:
    """Each choice a person made that Local Warming is keeping, from and to."""
    changes = []
    if room.mode != "auto":
        before, time = _before(room, "mode", "mode", "auto")
        changes.append(
            {
                "what": "Mode",
                "from": words.mode_name(before),
                "to": words.mode_name(room.mode),
                "time": time,
            }
        )
    if room.fan_mode != FAN_AUTO:
        before, time = _before(room, "fan", "fan_mode", FAN_AUTO)
        changes.append(
            {
                "what": "Fan",
                "from": fan_name(room, before),
                "to": fan_name(room, room.fan_mode),
                "time": time,
            }
        )
    return changes


def _before(
    room: RoomRunner, change: str, key: str, default: str
) -> tuple[str, str | None]:
    """The value before the latest change of this kind, and when it was made.

    Every record keeps the room's mode and fan after it, so the record before holds
    the value before.
    """
    records = room.history.records
    for index in range(len(records) - 1, -1, -1):
        if records[index]["change"] == change:
            before = records[index - 1][key] if index else default
            return before, records[index]["time"]
    return default, None


def _who(hass: HomeAssistant, user_id: str | None) -> dict[str, str]:
    """The person behind a change, where Home Assistant knows: their name and picture."""
    for person in hass.states.async_all("person") if user_id else ():
        if person.attributes.get("user_id") == user_id:
            shown = {"who": person.name}
            if picture := person.attributes.get("entity_picture"):
                shown["picture"] = picture
            return shown
    return {}


def _by(record: dict[str, Any]) -> str:
    if record["source"] == "local_warming":
        return "By Local Warming"
    if record["direct"]:
        return "On the AC"
    if record["source"] == "automation":
        name = record.get("automation")
        return f"Automation: {name}" if name else "By an automation"
    return "In Home Assistant"


def _icon(record: dict[str, Any]) -> str:
    """What kind of change it was, at a glance: by hand, automated or Local Warming's."""
    if record["source"] == "local_warming":
        return "fire"
    if record["source"] == "automation":
        return "robot-outline"
    return "remote" if record["direct"] else "account"


def _capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]
