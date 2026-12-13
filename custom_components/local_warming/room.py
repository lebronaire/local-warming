"""A room at runtime: a check reads everything into a snapshot, then decides and acts."""

import asyncio
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_FAN_MODE,
    ATTR_FAN_MODES,
    ATTR_HVAC_MODE,
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_STEP,
    SERVICE_SET_FAN_MODE,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
)
from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
)
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    STATE_HOME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import (
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    TemperatureConverter,
    TemperatureDeltaConverter,
)

from . import comfort, controller
from .const import (
    CLOTHING,
    CONF_AC,
    CONF_FAN_SPEEDS,
    CONF_HUMIDITY_SENSORS,
    CONF_OVERRIDES,
    CONF_PEOPLE,
    CONF_TEMPERATURE_SENSORS,
    DOMAIN,
    SIGNAL_STATUS,
    resolve_settings,
)
from .history import History
from .house import House, celsius, humidity, reading

_LOGGER = logging.getLogger(__name__)

RETRY_AFTER = timedelta(minutes=1)  # a command the AC didn't take is tried again
# A sensor starts a check once it has moved this far from the reading the last check used.
TEMPERATURE_MATTERS = 0.1  # °C
HUMIDITY_MATTERS = 1.0  # %
AC_UNAVAILABLE_REPAIR_AFTER = timedelta(minutes=10)
# A room with no temperature reading for this long has its AC turned off: nothing
# says it should be on. Shorter gaps, and restarts, leave the AC as it is.
NO_READING_OFF_AFTER = timedelta(minutes=10)
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)
CONTROLLED_MODES = ("heat", "cool", "fan_only")
FAN_AUTO = "auto"
ON_THERMOSTAT = "a change on the thermostat"
# When the AC was last seen in each of these modes, for the wait between them.
LAST_SEEN = {"heat": "last_heating", "cool": "last_cooling"}


def _to_celsius(hass: HomeAssistant, value: float) -> float:
    return TemperatureConverter.convert(
        value, hass.config.units.temperature_unit, UnitOfTemperature.CELSIUS
    )


def _from_celsius(hass: HomeAssistant, value: float) -> float:
    return TemperatureConverter.convert(
        value, UnitOfTemperature.CELSIUS, hass.config.units.temperature_unit
    )


def _average(values: list[float | None]) -> float | None:
    working = [value for value in values if value is not None]
    return sum(working) / len(working) if working else None


def automation_behind(hass: HomeAssistant, context: Context | None) -> str | None:
    """The automation or script a change came from, by name, where one can be found.

    An automation or script stamps its own state with its run, and its actions carry
    the same stamp.
    """
    if context is None:
        return None
    for domain in ("automation", "script"):
        for state in hass.states.async_all(domain):
            if state.context.id == context.id:
                return state.name
    return None


def source_of(context: Context | None) -> str:
    """Who made a change: an automation or script, or a person (dashboard, voice, the AC)."""
    if (
        context is not None
        and context.parent_id is not None
        and context.user_id is None
    ):
        return "automation"
    return "person"


@dataclass(frozen=True)
class Snapshot:
    """Everything a room cares about, read at one moment."""

    time: datetime = LONG_AGO
    ac: State | None = None
    ac_usable: bool = False
    fan_speeds: tuple[str, ...] = ()  # the AC's speeds this room uses, lowest first
    temperatures: dict[str, float | None] = field(default_factory=dict)  # °C
    humidities: dict[str, float | None] = field(default_factory=dict)
    people: dict[str, str | None] = field(default_factory=dict)
    everyone_away: bool = False
    people_moved: datetime | None = None  # when one of them last changed place
    outdoor_temperature: float | None = None  # °C, right now
    # Worked out from the readings above.
    room_temperature: float | None = None
    humidity: float | None = None
    shift: float = 0.0
    # In still air, as on the lowest fan speed: what people see and what control goes
    # by, so nothing the AC's fan does moves the number.
    feels_like: float | None = None
    # How far from the target the room may feel, for what it is doing right now.
    # Worked out once the check has seen what the AC is doing.
    comfortable: controller.ComfortableRange | None = None


# The safety stop: more of Local Warming's own commands to one AC
# than this, inside the window, and it stops until a person starts it again. Normal
# running never comes near: a mode change needs the room to cross the comfortable range.
SAFETY_WINDOW = timedelta(minutes=10)
MODE_CHANGE_CAP = 6
COMMAND_CAP = 20


class RoomRunner:
    """Holds one room at its target. Entities read from it and call into it."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        subentry: ConfigSubentry,
        house: House,
    ) -> None:
        self.hass = hass
        self.house = house
        self.room_id = subentry.subentry_id
        self.name = subentry.title
        self.ac_id: str = subentry.data[CONF_AC]
        self.temperature_ids: list[str] = subentry.data[CONF_TEMPERATURE_SENSORS]
        self.humidity_ids: list[str] = subentry.data[CONF_HUMIDITY_SENSORS]
        self.fan_mapping: dict[str, str] = subentry.data.get(CONF_FAN_SPEEDS, {})
        people = subentry.data.get(CONF_PEOPLE)
        self.people: list[str] = house.people if people is None else people
        self.settings = resolve_settings(
            dict(entry.options), subentry.data[CONF_OVERRIDES]
        )
        self.history = History(hass, self.room_id)
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.room_{self.room_id}"
        )
        self._listeners: list[Callable[[], None]] = []
        self._lock = asyncio.Lock()
        self._check_pending = False
        self._cancel_due: Callable[[], None] | None = None
        self._send_failed = False
        self._stopped = False

        # Saved across restarts.
        self.target: float | None = None
        self.mode = "auto"
        self.fan_mode = FAN_AUTO
        self.last_sent: dict[str, Any] = {}
        self.sent_at = LONG_AGO
        self.last_seen = dict.fromkeys(LAST_SEEN.values(), LONG_AGO)
        # Since when the AC has been on fan only, which Auto gives ten minutes.
        self.fan_only_since: datetime | None = None
        # As far as the AC has shown it goes, for an AC that reports a wider range
        # than it takes. Facts: forgotten once it goes further.
        self.ac_lowest: float | None = None
        self.ac_highest: float | None = None
        # When a person last chose Switch now.
        self.switch_now_at: datetime | None = None
        # Facts, never conclusions: when everyone
        # left, and when a person last changed the target or mode. Away is worked out
        # from them at every check; the last answer is kept only to record changes.
        self.everyone_away_since: datetime | None = None
        self.person_change_at: datetime | None = None
        self.away = False
        # Off, the thermostat sets the AC directly and Local Warming leaves it alone.
        self.in_control = True
        # When Local Warming stopped itself for sending this AC too many commands.
        # The one conclusion it keeps: it must outlast the readings that caused it.
        self.safety_stop_at: datetime | None = None
        # Its own commands inside the safety window: when, and whether a mode change.
        self._sent: list[tuple[datetime, bool]] = []
        self._counting = True
        # Feels-like over the last half hour, since the AC last heated or cooled:
        # whether the room is heading back to its target by itself. Not kept over a
        # restart: until there are readings again, it isn't.
        self.readings: tuple[tuple[datetime, float], ...] = ()
        # When to try a stopped room's off again, if the AC didn't take it.
        self._off_due: datetime | None = None
        # The setpoint last sent, to tell when the AC didn't keep it.
        self._asked: float | None = None

        # The last check, for the thermostat and the panel.
        self.snapshot = Snapshot()
        self.decision: controller.Decision | None = None
        self.ac_available = False
        self._ac_unavailable_since: datetime | None = None
        # Since when the room has had no temperature reading. Not kept over a
        # restart, when sensors take a moment to report: the time starts again.
        self._no_reading_since: datetime | None = None
        self.checks = 0
        self.next_check: datetime | None = None

    # --- Lifecycle ---

    async def async_start(self) -> list[Callable[[], None]]:
        await self.history.async_load()
        saved = await self._store.async_load()
        ac = self.hass.states.get(self.ac_id)
        if saved:
            self.target = saved["target"]
            self.mode = saved["mode"]
            self.fan_mode = saved["fan_mode"]
            self.switch_now_at = _parse(saved.get("switch_now_at"))
            self.everyone_away_since = _parse(saved.get("everyone_away_since"))
            self.person_change_at = _parse(saved.get("person_change_at"))
            self.away = saved.get("away", False)
            self.in_control = saved.get("in_control", True)
            self.safety_stop_at = _parse(saved.get("safety_stop_at"))
            self.fan_only_since = _parse(saved.get("fan_only_since"))
            self.ac_lowest = saved.get("ac_lowest")
            self.ac_highest = saved.get("ac_highest")
            seen = saved.get("last_seen", {})
            self.last_seen = {
                key: _parse(seen.get(key)) or LONG_AGO for key in LAST_SEEN.values()
            }
        elif self._ac_usable(ac):
            setpoint = ac.attributes.get(ATTR_TEMPERATURE)
            if setpoint is not None:
                self.target = self._clamp_target(_to_celsius(self.hass, setpoint))
            self.mode = "off" if ac.state == "off" else "auto"
        outdoor = (
            [self.house.outdoor_temperature] if self.house.outdoor_temperature else []
        )
        watched = [
            self.ac_id,
            *self.temperature_ids,
            *self.humidity_ids,
            *self.people,
            *outdoor,
        ]
        return [
            async_track_state_change_event(self.hass, watched, self._on_state_change),
            self.house.add_listener(
                lambda: self.schedule_check("the outdoor average changed")
            ),
            self._stop_checking,
        ]

    async def async_stop(self) -> None:
        """Save now, so a reload or restart starts from the latest state."""
        await self._store.async_save(self._saved_state())
        await self.history.async_save()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    # --- What the thermostat shows ---

    @property
    def ac_state(self) -> State | None:
        return self.hass.states.get(self.ac_id)

    @property
    def ac_modes(self) -> list[str]:
        ac = self.ac_state
        modes = ac.attributes.get(ATTR_HVAC_MODES, []) if ac else []
        return [mode for mode in CONTROLLED_MODES if mode in modes]

    @property
    def ac_fan_speeds(self) -> tuple[str, ...]:
        """The AC's fan speeds this room uses, lowest first."""
        return self._fan_speeds_of(self.ac_state)

    def _fan_speeds_of(self, ac: State | None) -> tuple[str, ...]:
        offered = ac.attributes.get(ATTR_FAN_MODES) or [] if ac else []
        return comfort.ranked_fan_speeds(self.fan_mapping, offered)

    @property
    def room_temperature(self) -> float | None:
        return self.snapshot.room_temperature

    @property
    def humidity(self) -> float | None:
        return self.snapshot.humidity

    @property
    def feels_like(self) -> float | None:
        """Feels-like in still air: what people see."""
        return self.snapshot.feels_like

    @property
    def shift(self) -> float:
        return self.snapshot.shift

    @property
    def comfortable(self) -> controller.ComfortableRange | None:
        """The comfortable range right now; None with no reading or no target."""
        return self.snapshot.comfortable

    def forecast(self, now: datetime) -> controller.Forecast | None:
        """Where the room is heading, while Auto is running it; None otherwise.

        As of now, not the last check: a room that has stopped moving sends no
        readings, so no check comes to say its trend is over.
        """
        if self.decision is None or self.decision.reason is None:
            return None
        return controller.forecast(
            self._controller_settings(),
            self.target,
            self.snapshot.feels_like,
            self.readings,
            now=now,
            **self.last_seen,
        )

    @property
    def no_reading(self) -> bool:
        """No temperature reading for long enough that the AC is turned off."""
        since = self._no_reading_since
        return since is not None and self.snapshot.time - since >= NO_READING_OFF_AFTER

    @property
    def manual(self) -> bool:
        """A person chose the mode or fan speed, which resume ends."""
        return self.mode != "auto" or self.fan_mode != FAN_AUTO

    # --- Local Warming on or off ---

    async def async_set_control(self, on: bool, context: Context | None) -> None:
        """Off, the AC works like a normal AC. On, Auto from the feels-like target."""
        if on == self.in_control:
            return
        self.in_control = on
        self.away = False
        if on:
            self.mode = "auto"
            self.fan_mode = FAN_AUTO
            self.person_change_at = None  # like Resume
        self.last_sent = {}  # what was set while off isn't a change
        self._start_again()
        self._record("control_on" if on else "control_off", context)
        await self.async_check(
            f"Local Warming turned {'on' if on else 'off'}", asked=True
        )

    def celsius_from_ha(self, value: float) -> float:
        return _to_celsius(self.hass, value)

    def ac_mode_as_thermostat(self, ac_mode: str) -> str:
        """The AC's own heat_cool shows as Auto when it has no auto of its own."""
        return "auto" if ac_mode == "heat_cool" and self._auto_is_heat_cool else ac_mode

    @property
    def _auto_is_heat_cool(self) -> bool:
        modes = self.ac_state.attributes.get(ATTR_HVAC_MODES, [])
        return "heat_cool" in modes and "auto" not in modes

    async def _pass_to_ac(
        self, service: str, data: dict[str, Any], context: Context | None
    ) -> None:
        await self.hass.services.async_call(
            CLIMATE_DOMAIN,
            service,
            {ATTR_ENTITY_ID: self.ac_id, **data},
            blocking=True,
            context=context,
        )
        await self.async_check(ON_THERMOSTAT)  # the thermostat shows the AC at once

    # --- People's changes on the thermostat ---

    async def async_resume(self, context: Context | None) -> None:
        """Mode and fan back to Auto; the target stays where the person left it.

        Local Warming runs the room again, so while everyone's away it goes straight
        to Away."""
        self.mode = "auto"
        self.fan_mode = FAN_AUTO
        self.person_change_at = None
        self._start_again()
        self._record("resume", context)
        await self.async_check("Resume", asked=True)

    async def async_switch_now(self, context: Context | None) -> None:
        """Skip the wait between heating and cooling, this once."""
        self.switch_now_at = dt_util.utcnow()
        self._record("switch_now", context)
        await self.async_check("Switch now", asked=True)

    async def async_set_target(self, target: float, context: Context | None) -> None:
        if not self.in_control:
            await self._pass_to_ac(
                SERVICE_SET_TEMPERATURE,
                {ATTR_TEMPERATURE: self._ac_value(target)},
                context,
            )
            return
        before = self.target
        # A change while everyone's away stands until they're home and leave again.
        self.person_change_at = dt_util.utcnow()
        self.target = self._clamp_target(target)
        if self.fan_mode != FAN_AUTO:
            self.fan_mode = FAN_AUTO  # a target change ends a held fan speed
        self._record("target", context, before)
        await self.async_check(ON_THERMOSTAT, asked=True)

    async def async_set_mode(self, mode: str, context: Context | None) -> None:
        if not self.in_control:
            if mode == "auto" and self._auto_is_heat_cool:
                mode = "heat_cool"
            await self._pass_to_ac(
                SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: mode}, context
            )
            return
        if mode == "auto":
            # Auto gives Local Warming the whole room again, so it is Resume.
            await self.async_resume(context)
            return
        self.person_change_at = dt_util.utcnow()
        self.mode = mode
        self._start_again()  # a person choosing the mode has taken charge
        self._record("mode", context)
        await self.async_check(ON_THERMOSTAT, asked=True)

    async def async_set_fan_mode(self, fan_mode: str, context: Context | None) -> None:
        if not self.in_control:
            await self._pass_to_ac(
                SERVICE_SET_FAN_MODE, {ATTR_FAN_MODE: fan_mode}, context
            )
            return
        self.fan_mode = fan_mode
        self._record("fan", context)
        await self.async_check(ON_THERMOSTAT, asked=True)

    # --- When a check runs ---

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if not self._too_small_to_matter(entity_id):
            self.schedule_check(f"{entity_id} changed")

    def _too_small_to_matter(self, entity_id: str) -> bool:
        """A sensor that has barely moved from the reading the last check used."""
        seen = self.snapshot
        state = self.hass.states.get(entity_id)
        if entity_id in seen.temperatures:
            before, now = seen.temperatures[entity_id], celsius(self.hass, state)
            matters = TEMPERATURE_MATTERS
        elif entity_id == self.house.outdoor_temperature:
            before, now = seen.outdoor_temperature, celsius(self.hass, state)
            matters = TEMPERATURE_MATTERS
        elif entity_id in seen.humidities:
            before, now, matters = (
                seen.humidities[entity_id],
                reading(state),
                HUMIDITY_MATTERS,
            )
        else:
            return False
        if before is None or now is None:
            return before is now
        return round(abs(now - before), 6) < matters

    @callback
    def schedule_check(self, why: str) -> None:
        """Changes arriving in the same moment share one check."""
        if self._check_pending:
            return
        self._check_pending = True
        # Not started at once, so the changes that come with this one are all in.
        self.hass.async_create_task(self.async_check(why), eager_start=False)

    @callback
    def _on_due(self, _now: datetime) -> None:
        self._cancel_due = None
        self.schedule_check("something was due")

    @callback
    def _stop_checking(self) -> None:
        """Unloaded: a check still waiting its turn does nothing."""
        self._stopped = True
        self._cancel_next_check()

    @callback
    def _cancel_next_check(self) -> None:
        if self._cancel_due is not None:
            self._cancel_due()
            self._cancel_due = None

    def _set_next_check(self, now: datetime) -> None:
        """One timer for the earliest moment the answer could change through time alone."""
        due = []
        if self.decision and self.decision.switch_at:
            due.append(self.decision.switch_at)
        if self.decision and self.decision.fan_only_until:
            due.append(self.decision.fan_only_until)
        if self.decision and self.decision.range_until:
            due.append(self.decision.range_until)
        if self.in_control and self.everyone_away_since is not None:
            due.append(
                self.everyone_away_since
                + timedelta(minutes=self.settings["away_after"])
            )
        if self._ac_unavailable_since is not None:
            due.append(self._ac_unavailable_since + AC_UNAVAILABLE_REPAIR_AFTER)
        if self.in_control and self._no_reading_since is not None:
            due.append(self._no_reading_since + NO_READING_OFF_AFTER)
        if self._send_failed:
            due.append(now + RETRY_AFTER)
        if self._off_due is not None:
            due.append(self._off_due)
        self._cancel_next_check()
        self.next_check = min((at for at in due if at > now), default=None)
        if self.next_check is not None:
            self._cancel_due = async_track_point_in_utc_time(
                self.hass, self._on_due, self.next_check
            )

    # --- A check: the snapshot, then decide and act ---

    async def async_check(self, why: str, asked: bool = False) -> None:
        """Read everything afresh, then put the AC right. Safe to run at any time.

        asked says a person asked for this check on the thermostat, so what it sends
        doesn't count towards the safety stop.
        """
        async with self._lock:
            self._check_pending = False
            if self._stopped:
                return
            _LOGGER.debug("%s: checking, because %s", self.name, why)
            self._counting = not asked
            now = dt_util.utcnow()
            seen = self.snapshot = self._take_snapshot(now)
            self.checks += 1
            self.decision = None
            self._send_failed = False
            self._issue("no_room_temperature", seen.room_temperature is None)
            if seen.room_temperature is not None:
                self._no_reading_since = None
            elif self._no_reading_since is None:
                self._no_reading_since = now
            # People first: with everyone away, a change on the AC is nobody's.
            self._note_people(seen)
            self._note_ac(seen)
            seen = self.snapshot = self._note_reading(seen)
            if self.in_control:
                self._work_out_away(seen)
                if self.ac_available and self.safety_stop_at is None:
                    await self._act(seen)
                elif self._off_due is not None and now >= self._off_due:
                    await self._stop_ac(seen)
            self._issue("safety_stop", self.safety_stop_at is not None)
            self._set_next_check(now)
            self._save()
            for listener in list(self._listeners):
                listener()
            async_dispatcher_send(self.hass, SIGNAL_STATUS)

    def _take_snapshot(self, now: datetime) -> Snapshot:
        """Part 1: everything the room cares about, read from Home Assistant now."""
        states = self.hass.states
        ac = states.get(self.ac_id)
        temperatures = {
            e: celsius(self.hass, states.get(e)) for e in self.temperature_ids
        }
        humidities = {e: reading(states.get(e)) for e in self.humidity_ids}
        where = {person: states.get(person) for person in self.people}
        people = {
            person: state.state if state else None for person, state in where.items()
        }
        room_temperature = _average(list(temperatures.values()))
        room_humidity = _average(list(humidities.values()))
        settings = self.settings
        average = self.house.running_average
        shift = 0.0
        if settings["outdoor_shift"] and average is not None:
            shift = comfort.outdoor_shift(
                average,
                settings["shift_strength"],
                settings["shift_zero_point"],
                settings["shift_cap"],
            )
        fan_speeds = self._fan_speeds_of(ac)
        feels_like = None
        if room_temperature is not None:
            feels_like = self._feels_like(
                room_temperature, room_humidity, shift, fan_speeds, None
            )
        outdoor_temperature = celsius(
            self.hass, states.get(self.house.outdoor_temperature or "")
        )
        return Snapshot(
            time=now,
            ac=ac,
            ac_usable=self._ac_usable(ac),
            fan_speeds=fan_speeds,
            temperatures=temperatures,
            humidities=humidities,
            people=people,
            # Someone unknown or unavailable counts as home.
            everyone_away=bool(people)
            and not any(
                where in (None, STATE_HOME, STATE_UNKNOWN, STATE_UNAVAILABLE)
                for where in people.values()
            ),
            people_moved=max(
                (state.last_changed for state in where.values() if state), default=None
            ),
            outdoor_temperature=outdoor_temperature,
            room_temperature=room_temperature,
            humidity=room_humidity,
            shift=shift,
            feels_like=feels_like,
        )

    def _note_reading(self, seen: Snapshot) -> Snapshot:
        """Keep the reading, and work out the comfortable range from the readings kept.

        After the AC has been looked at: readings from while it heats or cools, or
        can't be seen, don't count, and a target set on the AC moves the range.
        """
        now = seen.time
        left_alone = seen.ac_usable and now not in self.last_seen.values()
        self.readings = controller.note_reading(
            self.readings, now, seen.feels_like, left_alone
        )
        if seen.feels_like is None or self.target is None:
            return seen
        comfortable = controller.comfortable_range(
            self._controller_settings(),
            self.target,
            seen.feels_like,
            self.readings,
            now=now,
            **self.last_seen,
        )
        return replace(seen, comfortable=comfortable)

    def _feels_like(
        self,
        room_temperature: float,
        room_humidity: float | None,
        shift: float,
        fan_speeds: tuple[str, ...],
        fan_speed: str | None,
    ) -> float:
        v = comfort.air_speed(fan_speeds, fan_speed, self.settings["top_air_speed"])
        return comfort.feels_like(
            room_temperature,
            room_humidity,
            v,
            CLOTHING,
            self.settings["activity"],
            shift,
        )

    def _note_people(self, seen: Snapshot) -> None:
        """Since when everyone has been away, kept even while Local Warming is off."""
        if not seen.everyone_away:
            self.everyone_away_since = None
        elif self.everyone_away_since is None:
            self.everyone_away_since = seen.people_moved  # when the last one left

    def _everyone_gone(self, now: datetime) -> bool:
        """Whether all the room's people have been away long enough to count."""
        since = self.everyone_away_since
        return since is not None and now - since >= timedelta(
            minutes=self.settings["away_after"]
        )

    def _goes_away(self) -> bool:
        """Whether the room is one that goes Away while everyone's away: not Off, and
        nobody changed its target or mode on the thermostat since they left."""
        since = self.everyone_away_since
        return self.mode != "off" and (
            self.person_change_at is None or self.person_change_at <= since
        )

    @property
    def away_at(self) -> datetime | None:
        """When the room goes Away, while everyone's away and it hasn't yet."""
        since = self.everyone_away_since
        if since is None or self.away or not self.in_control or not self._goes_away():
            return None
        return since + timedelta(minutes=self.settings["away_after"])

    def _work_out_away(self, seen: Snapshot) -> None:
        """Away, worked out afresh from where people are and what they chose.

        Away whenever everyone has been away long enough, the room isn't Off and nobody
        changed its target or mode on the thermostat since they left.
        """
        since = self.everyone_away_since
        away = self._everyone_gone(seen.time) and self._goes_away()
        if away:
            # A choice from before everyone left is dropped: Auto when someone's back.
            self.mode = "auto"
            self.fan_mode = FAN_AUTO
        if away != self.away:
            self.away = away
            if away:
                self._record("away", None, source="local_warming")
            elif since is None:
                self._record("home", None, source="local_warming")

    async def _act(self, seen: Snapshot) -> None:
        """Part 2: what the AC should be doing, sent only where it differs."""
        if self.away or self.mode == "off":
            if self.mode == "off":
                self.decision = controller.Decision()
            if seen.ac.state != "off":
                await self._send(controller.Decision(mode="off"), seen)
        elif seen.feels_like is not None and self.target is not None:
            await self._control(seen)
        elif self.no_reading and seen.ac.state != "off":
            # Until then the AC is left as it is.
            await self._send(controller.Decision(mode="off"), seen)
            if self.ac_state.state == "off":
                self._record("no_reading", None, source="local_warming")

    async def _control(self, seen: Snapshot) -> None:
        fan_speeds = seen.fan_speeds
        # How much each fan speed lowers feels-like, against still air.
        fan_reach = tuple(
            seen.feels_like
            - self._feels_like(
                seen.room_temperature, seen.humidity, seen.shift, fan_speeds, speed
            )
            for speed in fan_speeds
        )
        room = controller.Room(
            target=self.target,
            feels_like=seen.feels_like,
            humidity=seen.humidity,
            mode=self.mode,
            fan_mode=self.fan_mode,
            ac=self._controller_ac(seen.ac, fan_speeds),
            fan_reach=fan_reach,
            switch_now_at=self.switch_now_at,
            fan_only_since=self.fan_only_since,
            outdoor_temperature=seen.outdoor_temperature,
            readings=self.readings,
            settings=self._controller_settings(),
            **self.last_seen,
        )
        decision = controller.decide(room, seen.time)
        if self._refused(decision, seen):
            ac = self._controller_ac(seen.ac, fan_speeds)
            decision = controller.decide(replace(room, ac=ac), seen.time)
        self.decision = decision
        await self._send(decision, seen)

    def _refused(self, decision: controller.Decision, seen: Snapshot) -> bool:
        """Whether the AC didn't keep the setpoint just sent, which is asked for again.

        What it holds instead is as far as it goes. Sending it
        again would only bring the same answer back, command after command.
        """
        if (
            decision.setpoint is None
            or decision.setpoint != self._asked
            or seen.time - self.sent_at >= controller.SETTLING_TIME
        ):
            return False
        held = seen.ac.attributes.get(ATTR_TEMPERATURE)
        if held is None:
            return False
        held = _to_celsius(self.hass, held)
        if held > decision.setpoint:
            self.ac_lowest = held
        else:
            self.ac_highest = held
        _LOGGER.info(
            "%s: the AC kept %s when sent %s, so it isn't sent more than that",
            self.name,
            held,
            decision.setpoint,
        )
        return True

    def _controller_ac(self, ac: State, fan_speeds: tuple[str, ...]) -> controller.Ac:
        attributes = ac.attributes
        setpoint = attributes.get(ATTR_TEMPERATURE)
        modes = attributes.get(ATTR_HVAC_MODES, [])
        step = self._ac_step(ac)
        # Min / Max temperature limit the AC as well as targets:
        # many ACs report a wider range than they accept. On the AC's step, inward.
        lowest = math.ceil(round(self.settings["target_min"] / step, 6)) * step
        highest = math.floor(round(self.settings["target_max"] / step, 6)) * step
        if self.ac_lowest is not None:
            lowest = max(lowest, self.ac_lowest)
        if self.ac_highest is not None:
            highest = min(highest, self.ac_highest)
        return controller.Ac(
            mode=ac.state,
            setpoint=self.target
            if setpoint is None
            else _to_celsius(self.hass, setpoint),
            fan_speed=attributes.get(ATTR_FAN_MODE),
            modes=frozenset(mode for mode in CONTROLLED_MODES if mode in modes),
            fan_speeds=fan_speeds,
            step=step,
            min_setpoint=max(
                lowest, _to_celsius(self.hass, attributes.get(ATTR_MIN_TEMP, 7))
            ),
            max_setpoint=min(
                highest, _to_celsius(self.hass, attributes.get(ATTR_MAX_TEMP, 35))
            ),
            temperature=None
            if (reading := attributes.get(ATTR_CURRENT_TEMPERATURE)) is None
            else _to_celsius(self.hass, reading),
        )

    def _ac_step(self, ac: State) -> float:
        """The AC's setpoint step in °C. Without one, whole °F or half °C."""
        fahrenheit = (
            self.hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT
        )
        step = ac.attributes.get(ATTR_TARGET_TEMP_STEP) or (1.0 if fahrenheit else 0.5)
        return TemperatureDeltaConverter.convert(
            step, self.hass.config.units.temperature_unit, UnitOfTemperature.CELSIUS
        )

    def _controller_settings(self) -> controller.Settings:
        s = self.settings
        return controller.Settings(
            near_side=s["near_side"],
            far_side=s["far_side"],
            switch_wait=timedelta(minutes=s["switch_wait"]),
            fan_when_hot_outside=s["hot_outside_fan"]
            and self.house.outdoor_temperature is not None,
            hot_outside_by=s["hot_outside_by"],
        )

    def _start_again(self) -> None:
        """A person has taken charge, which ends a safety stop."""
        self.safety_stop_at = None
        self._off_due = None
        self._sent = []

    def _one_too_many(self, mode_change: bool, now: datetime) -> bool:
        """Whether one more command would pass what normal running ever sends."""
        self._sent = [sent for sent in self._sent if now - sent[0] < SAFETY_WINDOW]
        if len(self._sent) >= COMMAND_CAP:
            return True
        return mode_change and sum(mode for _, mode in self._sent) >= MODE_CHANGE_CAP

    async def _safety_stop(self, seen: Snapshot) -> None:
        """Stop for good: the AC off, once, and nothing more until a person says."""
        self.safety_stop_at = seen.time
        self.decision = None
        _LOGGER.warning(
            "%s: stopped, after sending the AC too many commands in %s",
            self.name,
            SAFETY_WINDOW,
        )
        self._record("safety_stop", None, source="local_warming")
        await self._stop_ac(seen)

    async def _stop_ac(self, seen: Snapshot) -> None:
        """The stopped room's AC off. One the AC didn't take is tried again later,
        like any command, or the AC would be left running with nothing watching it."""
        self._counting = False
        self._off_due = None
        if self.ac_state.state != "off":
            await self._send(controller.Decision(mode="off"), seen)
            if self._send_failed:
                self._off_due = seen.time + RETRY_AFTER

    async def _send(self, decision: controller.Decision, seen: Snapshot) -> None:
        """Send the decision to the AC: mode, then setpoint, then fan speed."""
        now = seen.time
        calls = []
        if decision.mode is not None:
            calls.append((SERVICE_SET_HVAC_MODE, ATTR_HVAC_MODE, decision.mode, "mode"))
        if decision.setpoint is not None:
            calls.append(
                (
                    SERVICE_SET_TEMPERATURE,
                    ATTR_TEMPERATURE,
                    self._ac_value(decision.setpoint),
                    "setpoint",
                )
            )
        if decision.fan_speed is not None:
            calls.append(
                (SERVICE_SET_FAN_MODE, ATTR_FAN_MODE, decision.fan_speed, "fan")
            )
        for service, key, value, what in calls:
            if self._counting:
                if self._one_too_many(what == "mode", now):
                    await self._safety_stop(seen)
                    return
                self._sent.append((now, what == "mode"))
            try:
                await self.hass.services.async_call(
                    CLIMATE_DOMAIN,
                    service,
                    {ATTR_ENTITY_ID: self.ac_id, key: value},
                    blocking=True,
                )
            except HomeAssistantError as err:
                _LOGGER.warning(
                    "%s: the AC did not accept a command: %s", self.name, err
                )
                self._send_failed = True  # tried again soon
                self._ac_gone(now)
                return
            self.sent_at = now
            if what == "mode":
                self.last_sent["mode"] = decision.mode
            elif what == "setpoint":
                self.last_sent["setpoint"] = decision.setpoint
                self._asked = decision.setpoint
            else:
                self.last_sent["fan"] = decision.fan_speed

    def _ac_value(self, setpoint: float) -> float:
        """A °C setpoint in the units Home Assistant uses for the AC, on the AC's step."""
        ac = self.ac_state
        step = (ac.attributes.get(ATTR_TARGET_TEMP_STEP) if ac else None) or 0.1
        value = _from_celsius(self.hass, setpoint)
        return round(round(value / step) * step, 2)

    # --- The AC changed: unavailable, back, or a direct change ---

    def _ac_usable(self, ac: State | None) -> bool:
        return ac is not None and ac.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def _ac_gone(self, now: datetime) -> None:
        """The AC can't be seen or didn't take a command: nothing is known about it."""
        self.ac_available = False
        self.last_sent = {}
        if self._ac_unavailable_since is None:
            self._ac_unavailable_since = now
        if now - self._ac_unavailable_since >= AC_UNAVAILABLE_REPAIR_AFTER:
            self._issue("ac_unavailable", True)

    def _take_baseline(self, ac: State) -> None:
        """The AC as it is now becomes what later checks compare it with."""
        self.ac_available = True
        setpoint = ac.attributes.get(ATTR_TEMPERATURE)
        self.last_sent = {
            "mode": ac.state,
            "setpoint": None if setpoint is None else _to_celsius(self.hass, setpoint),
            "fan": ac.attributes.get(ATTR_FAN_MODE),
        }

    def _note_ac(self, seen: Snapshot) -> None:
        """Compare the AC with what was last sent: a difference is a person's change.

        Found from the AC's state at the check, not from seeing it change.
        """
        ac, now = seen.ac, seen.time
        if not seen.ac_usable:
            self._ac_gone(now)
            return
        if not self.ac_available:
            self._ac_unavailable_since = None
            self._issue("ac_unavailable", False)
        for mode, key in LAST_SEEN.items():
            if mode in (ac.state, self.last_sent.get("mode")):
                self.last_seen[key] = now  # heating or cooling, or was until just now
        if ac.state != "fan_only":
            self.fan_only_since = None
        elif self.fan_only_since is None:
            self.fan_only_since = now
        self._forget_limits(ac)
        if not self.in_control:
            self.ac_available = True
            self.last_sent = {}
            return
        if not self.last_sent:
            # Local Warming couldn't see the AC until now (a restart, or the AC was
            # unavailable): differences are its own defaults, not a person's change.
            self.sent_at = LONG_AGO
            self._take_baseline(ac)
            return
        if now - self.sent_at < controller.SETTLING_TIME:
            # Not a person's change, but where the AC ended up: later checks compare
            # with this, not with what was sent.
            self._take_baseline(ac)
            return
        if self._everyone_gone(now):
            # Nobody is home to use the remote, so the AC changed by itself: not a
            # person's change. The same check puts it right, as after it was unavailable.
            self._take_baseline(ac)
            return
        sent = self.last_sent
        context = ac.context
        if ac.state != sent.get("mode"):
            self._follow_ac_mode(ac.state, context)
        setpoint = ac.attributes.get(ATTR_TEMPERATURE)
        if (
            setpoint is not None
            and sent.get("setpoint") is not None
            and self.target is not None
        ):
            setpoint = _to_celsius(self.hass, setpoint)
            if controller.is_direct_change(
                sent["setpoint"], setpoint, self._ac_step(ac)
            ):
                before = self.target
                self.target = self._clamp_target(setpoint)  # the number they set
                self.person_change_at = now
                self._record("target", context, before, direct=True)
            sent["setpoint"] = setpoint  # an AC's rounding becomes its own value
        fan = ac.attributes.get(ATTR_FAN_MODE)
        if fan != sent.get("fan"):
            self.fan_mode = fan if fan in seen.fan_speeds else FAN_AUTO
            sent["fan"] = fan
            self._record("fan", context, direct=True)

    def _forget_limits(self, ac: State) -> None:
        """The AC seen past a limit it showed has gone further: the limit is gone."""
        setpoint = ac.attributes.get(ATTR_TEMPERATURE)
        if setpoint is None:
            return
        setpoint = _to_celsius(self.hass, setpoint)
        half = self._ac_step(ac) / 2
        if self.ac_lowest is not None and setpoint < self.ac_lowest - half:
            self.ac_lowest = None
        if self.ac_highest is not None and setpoint > self.ac_highest + half:
            self.ac_highest = None

    def _follow_ac_mode(self, ac_mode: str, context: Context) -> None:
        self.last_sent["mode"] = ac_mode
        self.person_change_at = dt_util.utcnow()
        if ac_mode == "off":
            self.mode = "off"
        else:
            # Turned on or switched by remote: that mode counts as forced.
            self.mode = ac_mode if ac_mode in CONTROLLED_MODES else "auto"
        self._record("mode", context, direct=True)

    # --- Helpers ---

    def _clamp_target(self, target: float) -> float:
        return max(
            self.settings["target_min"], min(self.settings["target_max"], target)
        )

    def _record(
        self,
        change: str,
        context: Context | None,
        target_before: float | None = None,
        direct: bool = False,
        source: str | None = None,
    ) -> None:
        ac = self.ac_state
        attributes = ac.attributes if ac else {}
        outdoor = self.hass.states
        automation = None if source else automation_behind(self.hass, context)
        if automation:
            source = "automation"
        self.history.add(
            {
                "time": dt_util.utcnow().isoformat(),
                "room": self.name,
                "change": change,
                "direct": direct,
                "source": source or source_of(context),
                "user_id": context.user_id if context else None,
                "automation": automation,
                "target_before": self.target
                if target_before is None
                else target_before,
                "target_after": self.target,
                "mode": self.mode,
                "fan_mode": self.fan_mode,
                "outdoor_shift": self.shift,
                "room_temperature": self.room_temperature,
                "humidity": self.humidity,
                "feels_like": self.feels_like,
                "outdoor_temperature": celsius(
                    self.hass, outdoor.get(self.house.outdoor_temperature or "")
                ),
                "outdoor_humidity": humidity(
                    outdoor.get(self.house.outdoor_humidity or "")
                ),
                "running_average": self.house.running_average,
                "ac_mode": ac.state if ac else None,
                "ac_setpoint": attributes.get(ATTR_TEMPERATURE),
                "ac_fan_speed": attributes.get(ATTR_FAN_MODE),
            },
            context,
        )
        self._save()

    def _issue(self, kind: str, active: bool) -> None:
        issue_id = f"{kind}_{self.room_id}"
        if active:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=kind,
                translation_placeholders={"room": self.name},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def _save(self) -> None:
        self._store.async_delay_save(self._saved_state, 5)

    def _saved_state(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "mode": self.mode,
            "fan_mode": self.fan_mode,
            "switch_now_at": _iso(self.switch_now_at),
            "everyone_away_since": _iso(self.everyone_away_since),
            "person_change_at": _iso(self.person_change_at),
            "away": self.away,
            "in_control": self.in_control,
            "safety_stop_at": _iso(self.safety_stop_at),
            "fan_only_since": _iso(self.fan_only_since),
            "ac_lowest": self.ac_lowest,
            "ac_highest": self.ac_highest,
            "last_seen": {key: _iso(value) for key, value in self.last_seen.items()},
        }


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _parse(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)
