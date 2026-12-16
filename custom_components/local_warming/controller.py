"""How the AC delivers the target. Pure functions, no Home Assistant imports. Temperatures in °C.

Every answer comes from what the room and the AC are doing right now, so the same
readings always give the same answer and nothing waits its turn. In Auto the AC runs
to the target and then goes off until the room leaves the comfortable range. A side of
the range reaches further while the room is heading back to its target by itself, and
for an hour after the AC ran the other way, so a room just cooled isn't heated. The one
wait is before switching between heating and cooling, which protects the AC's
compressor. The one time limit is on fan only, which gives way to cooling if the room
is still too warm.
"""

import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Settings:
    """Control settings, already resolved from house defaults and room overrides."""

    # How far from the target Auto starts the AC (comfortable_range): the near side,
    # and the far side for a room heading back or in the hour after a run.
    near_side: float = 0.5
    far_side: float = 2.0
    # Between the AC heating and cooling, either way: protects its compressor.
    switch_wait: timedelta = timedelta(minutes=5)
    # Inside the comfortable range in Auto, run the fan when it's this much hotter outside than
    # the room feels. Off for a room with no outdoor source.
    fan_when_hot_outside: bool = True
    hot_outside_by: float = 2.0


# Fixed by the design, not settings.
FAN_ONLY_HUMIDITY_LIMIT = 60.0  # %; above this, cooling is needed to dry the air
FAN_HIGHEST_BEYOND = 1.5  # °C from the target
FAN_DRYING_HUMIDITY = 60.0  # %; above this, cooling uses the lowest speed
# After Local Warming sends a command, the AC's reports are not a person's change.
SETTLING_TIME = timedelta(seconds=30)
OTHER_WAY = {"heat": "cool", "cool": "heat"}
REASONS = {"heat": "heating", "cool": "cooling"}
# How long Auto leaves the AC on fan only with the room still above the comfortable range. Fan
# only moves air and cools nothing, so past this the AC cools.
FAN_ONLY_TIME = timedelta(minutes=10)
# The fan for a hot day stops this much less hot outside than it started, so an
# outdoor reading that jitters can't turn it on and off.
HOT_OUTSIDE_STOP_BELOW = 1.0  # °C
# Heading back: feels-like at least this much closer to the target than it was this
# long ago.
LOOK_BACK = timedelta(minutes=30)
HEADING_BACK_BY = 0.1  # °C
# The AC carries a room on past where it stops. For this long after it heats, cooling
# starts only at the far side, and the same the other way.
AFTER_A_RUN = timedelta(hours=1)
# The forecast carries the room's trend this far ahead, and needs readings from at
# least this long: a line drawn from a minute or two of readings points anywhere.
FORECAST_AHEAD = timedelta(hours=1)
FORECAST_NEEDS = timedelta(minutes=10)


@dataclass(frozen=True)
class Ac:
    """What the AC is doing now and what it can do."""

    mode: str  # off, heat, cool or fan_only
    setpoint: float
    fan_speed: str | None
    modes: frozenset[str]
    fan_speeds: tuple[str, ...]  # rankable speeds, lowest first
    step: float
    min_setpoint: float
    max_setpoint: float
    temperature: float | None = None  # what the AC's own sensor reads


@dataclass(frozen=True)
class Room:
    target: float
    # How the room feels in still air: the number people see. Never how it feels
    # with the AC's fan on. The fan changes that the moment it starts, and an answer
    # worked out from it would undo itself: fan only makes a warm room feel cool,
    # heating answers, stops at once because the room is still warm, and the fan
    # starts again. Going by still air, what the AC is doing never changes what the
    # room is taken to feel like.
    feels_like: float
    humidity: float | None
    mode: str  # the thermostat's mode: off, auto, heat, cool or fan_only
    fan_mode: str  # auto, or a speed the user is holding
    ac: Ac
    # How much each of the AC's fan speeds lowers feels-like, against still air: the
    # same whatever the AC is doing now. In the order of ac.fan_speeds. From comfort.py.
    fan_reach: tuple[float, ...]
    last_heating: datetime  # the last time the AC was seen heating
    last_cooling: datetime  # the last time the AC was seen cooling
    switch_now_at: datetime | None = None  # when a person last skipped the wait
    fan_only_since: datetime | None = None  # since when the AC has been on fan only
    outdoor_temperature: float | None = None  # what it is outside right now
    # Feels-like in still air over the look-back, oldest first, each with when it was
    # read. Only from since the AC last heated or cooled: what the AC did to the room
    # says nothing about what the room does alone.
    readings: tuple[tuple[datetime, float], ...] = ()
    settings: Settings = field(default_factory=Settings)


@dataclass(frozen=True)
class ComfortableRange:
    """How far from the target the room may feel before Auto starts the AC."""

    # Why one side is at the far side: cooling_down, warming_up, just_heated or
    # just_cooled. None with both sides near.
    why: str | None
    heat_under: float
    cool_over: float
    # How far the near side reaches. Both sides can be far, so it is kept, not worked
    # out from them.
    near: float
    until: datetime | None = None  # when time alone could bring the far side back

    def holds(self, gap: float) -> bool:
        return -self.heat_under <= gap <= self.cool_over

    def close(self, gap: float) -> bool:
        """Close to the target: no further from it, either way, than the near side."""
        return abs(gap) <= self.near


@dataclass(frozen=True)
class Decision:
    """What to send to the AC. None means leave it as it is.

    waiting_for is the mode Auto will switch to at switch_at, once the wait that protects the AC
    is over. fan_only_until is when fan only gives way to cooling, if the room is
    still above the comfortable range then. reason says why, in Auto: cooling, heating,
    fan_first, fan_enough, fan_hot_outside, or for an AC that is off what set its
    start points: idle, or why a side is at the far side (ComfortableRange.why).
    range_until is when time alone could move a start point.
    """

    mode: str | None = None
    setpoint: float | None = None
    fan_speed: str | None = None
    waiting_for: str | None = None
    switch_at: datetime | None = None
    fan_only_until: datetime | None = None
    range_until: datetime | None = None
    reason: str | None = None


def comfortable_range(
    settings: Settings,
    target: float,
    feels_like: float,
    readings: tuple[tuple[datetime, float], ...],
    last_heating: datetime,
    last_cooling: datetime,
    now: datetime,
) -> ComfortableRange:
    """The comfortable range for what the room is doing right now.

    A side is at the far side for one of two reasons. The AC ran the other way in the
    last hour, and would carry the room past the target itself: known ahead, so the
    side is far wherever the room is, and the card says where the AC really starts.
    Or the room is past the near side on it and heading back: feels-like is closer to
    the target than it was half an hour ago, so left alone it gets there. With nothing
    to compare with, the room isn't heading back. Where both sides are far, the side
    the room is on says why.
    """
    near = settings.near_side
    far = max(near, settings.far_side)
    gap = feels_like - target
    over = gap > 0
    moved, moved_until = _moved(readings, feels_like, now)
    back = abs(gap) > near and round(-moved if over else moved, 6) >= HEADING_BACK_BY
    cool = _far_because(
        now, last_heating, "just_heated", over and back, "cooling_down", moved_until
    )
    heat = _far_because(
        now, last_cooling, "just_cooled", not over and back, "warming_up", moved_until
    )
    reasons = [side for side in ((cool, heat) if over else (heat, cool)) if side]
    if not reasons:
        return ComfortableRange(None, near, near, near)
    return ComfortableRange(
        reasons[0][0],
        far if heat else near,
        far if cool else near,
        near,
        min(until for _, until in reasons),
    )


def _far_because(
    now: datetime,
    ran: datetime,
    just_ran: str,
    heading_back: bool,
    by_itself: str,
    moved_until: datetime,
) -> tuple[str, datetime] | None:
    """Why one side is at the far side, and when time alone could end it; None if it
    is near. ran is when the AC last ran the other way."""
    if now - ran < AFTER_A_RUN:
        return just_ran, ran + AFTER_A_RUN
    if heading_back:
        return by_itself, moved_until
    return None


def _moved(
    readings: tuple[tuple[datetime, float], ...], feels_like: float, now: datetime
) -> tuple[float, datetime]:
    """How far feels-like has moved over the look-back, and when that could change
    through time alone.

    Now is compared with the reading in force at the start of the look-back, or with
    the oldest there is. The answer can change once the reading after that one is as
    old as the look-back.
    """
    points = (*readings, (now, feels_like))
    index = _reference(points, now)
    following = points[min(index + 1, len(points) - 1)]
    return feels_like - points[index][1], following[0] + LOOK_BACK


def _reference(points: tuple[tuple[datetime, float], ...], now: datetime) -> int:
    """Which reading now is compared with: the one in force at the start of the
    look-back, or the oldest there is."""
    start = now - LOOK_BACK
    return max((i for i, (at, _) in enumerate(points) if at <= start), default=0)


def decide(room: Room, now: datetime) -> Decision:
    if room.mode == "off":
        return Decision()
    gap = room.feels_like - room.target
    comfortable = comfortable_range(
        room.settings,
        room.target,
        room.feels_like,
        room.readings,
        room.last_heating,
        room.last_cooling,
        now,
    )
    inside_band = comfortable.holds(gap)
    close = comfortable.close(gap)
    mode = waiting_for = switch_at = None
    fan_for_hot_day = False
    if room.mode != "auto":
        if room.ac.mode != room.mode:
            mode = room.mode  # a forced mode applies at once
    else:
        stopping = _reached_target(room, gap)
        fan_on = room.ac.mode == "fan_only"
        # The fan starts only close to the target. Once on, it keeps going while the
        # room is inside the comfortable range.
        starts = close and (stopping or room.ac.mode == "off")
        if ((fan_on and inside_band) or starts) and _hot_outside(room):
            # Instead of off, the fan, so the room keeps feeling right on a hot day.
            mode = None if fan_on else "fan_only"
            # With no outdoor reading the fan is only being left as it is.
            fan_for_hot_day = room.outdoor_temperature is not None
        elif stopping:
            mode = "off"
        if not inside_band:
            # Past the target and out the other side, the AC goes off and what
            # comes next is worked out in the same check.
            wanted, switch_at = _auto_mode(room, gap, comfortable, now, mode == "off")
            if switch_at is None:
                mode = wanted or mode
            else:
                waiting_for = wanted
    running = mode or room.ac.mode
    fan_only_until = None
    if running == "fan_only" and room.mode == "auto" and not inside_band:
        fan_only_until = (room.fan_only_since or now) + FAN_ONLY_TIME
    setpoint = fan_speed = None
    if running != "off":  # an AC that is off, or going off, is sent nothing else
        setpoint = _setpoint(room, gap, close, running, mode is not None)
        fan_speed = _fan_speed(room, gap, comfortable, running)
    reason = range_until = None
    if room.mode == "auto":
        range_until = comfortable.until
        if running in REASONS:
            reason = REASONS[running]
        elif running == "off":
            reason = comfortable.why or "idle"
        elif fan_for_hot_day:
            reason = "fan_hot_outside"
        else:
            reason = "fan_enough" if inside_band else "fan_first"
    return Decision(
        mode=mode,
        setpoint=setpoint,
        fan_speed=fan_speed,
        waiting_for=waiting_for,
        switch_at=switch_at,
        fan_only_until=fan_only_until,
        range_until=range_until,
        reason=reason,
    )


@dataclass(frozen=True)
class Forecast:
    """Where the room is heading if it keeps going as it has.

    feels_like is what it would feel like at until. starts is the mode Auto would
    start on the way there, at starts_at; None when the room stays inside its
    comfortable range.
    """

    feels_like: float
    until: datetime
    starts: str | None = None
    starts_at: datetime | None = None


def forecast(
    settings: Settings,
    target: float,
    feels_like: float,
    readings: tuple[tuple[datetime, float], ...],
    last_heating: datetime,
    last_cooling: datetime,
    now: datetime,
) -> Forecast | None:
    """The room's trend over the look-back, carried forward as a straight line.

    None without readings from long enough to draw one: after a restart, and while
    the AC heats or cools or has only just stopped. The line says nothing about what
    the AC will do to the room, only where the room goes left alone, so Auto starting
    is as far as it reaches for the AC.
    """
    points = (*readings, (now, feels_like))
    since, was = points[_reference(points, now)]
    if now - since < FORECAST_NEEDS:
        return None
    rate = (feels_like - was) / (now - since).total_seconds()  # °C a second
    ahead = FORECAST_AHEAD.total_seconds()
    until = now + FORECAST_AHEAD
    heading = Forecast(feels_like + rate * ahead, until)
    if rate == 0:
        return heading
    # Where Auto starts on the side the room is moving to: the near side, or the far
    # side while the hour after the AC ran the other way lasts.
    rising = rate > 0
    ran = last_heating if rising else last_cooling
    far = max(settings.near_side, settings.far_side)
    reach = far if now - ran < AFTER_A_RUN else settings.near_side
    seconds = (target + (reach if rising else -reach) - feels_like) / rate
    if not 0 < seconds <= ahead:
        return heading  # already past it, or not reached within the hour
    return replace(
        heading,
        starts="cool" if rising else "heat",
        starts_at=now + timedelta(seconds=seconds),
    )


def note_reading(
    readings: tuple[tuple[datetime, float], ...],
    now: datetime,
    feels_like: float | None,
    left_alone: bool,
) -> tuple[tuple[datetime, float], ...]:
    """The room's readings over the look-back, with this one added.

    left_alone is False while the AC heats or cools, or can't be seen: what the AC
    does to the room says nothing about what the room does alone, so the readings
    start again. Kept: the reading in force at the start of the look-back and each
    one since, a reading being a feels-like that differs from the one before.
    """
    if not left_alone:
        return ()
    if feels_like is not None and feels_like != (readings or ((now, None),))[-1][1]:
        readings = (*readings, (now, feels_like))
    start = now - LOOK_BACK
    oldest = max((i for i, (at, _) in enumerate(readings) if at <= start), default=0)
    return readings[oldest:]


def is_direct_change(last_sent: float, ac_now: float, step: float) -> bool:
    """Whether someone changed the AC's setpoint on the AC itself.

    Less than a step is the AC's own rounding.
    """
    return abs(ac_now - last_sent) >= step


def _reached_target(room: Room, gap: float) -> bool:
    """Whether Auto's work is done, so the AC goes off.

    It then stays off until the room leaves the comfortable range.
    """
    if room.ac.mode == "heat":
        return gap >= 0
    return room.ac.mode in ("cool", "fan_only") and gap <= 0


def _hot_outside(room: Room) -> bool:
    """Whether it's hot enough outside for Auto to run the fan in a comfortable room.

    Hotter than the room feels by the setting to start, and by a degree less to keep
    going, worked out from what the AC is doing now. With no outdoor reading the fan
    is left as it is, so a reading that drops out can't turn the AC off and on.
    """
    settings = room.settings
    if not settings.fan_when_hot_outside or "fan_only" not in room.ac.modes:
        return False
    running = room.ac.mode == "fan_only"
    if room.outdoor_temperature is None:
        return running
    hotter_by = settings.hot_outside_by
    if running:
        return room.outdoor_temperature - room.feels_like > (
            hotter_by - HOT_OUTSIDE_STOP_BELOW
        )
    return room.outdoor_temperature - room.feels_like >= hotter_by


def _auto_mode(
    room: Room,
    gap: float,
    comfortable: ComfortableRange,
    now: datetime,
    stopping: bool,
) -> tuple[str | None, datetime | None]:
    """The mode Auto wants for a room outside the comfortable range, and when it may start.

    Returns the mode (None to keep the current one) and the end of the wait between
    heating and cooling where there is one. stopping says the AC is going off in this
    same check, so it counts as off here.
    """
    ac = room.ac
    ac_mode = "off" if stopping else ac.mode
    fan_only_over = (
        ac_mode == "fan_only"
        and room.fan_only_since is not None
        and now - room.fan_only_since >= FAN_ONLY_TIME
    )
    if gap < 0:
        wanted = "heat"
    # Once heating or cooling, the AC is never dropped to fan only: that would start
    # and stop its compressor as the room moves around the comfortable range. After 10 minutes of
    # fan only, cooling takes over.
    elif (
        ac_mode not in OTHER_WAY
        and not fan_only_over
        and _fan_only_suits(room, gap, comfortable)
    ):
        wanted = "fan_only"
    else:
        wanted = "cool"
    other = OTHER_WAY.get(wanted)
    # An AC running the other way has passed the target by here, so it is stopping.
    if wanted == ac_mode or wanted not in ac.modes:
        return None, None
    if other is None:
        return wanted, None
    # The AC goes off once it reaches the target, so the wait counts from when it
    # was last running the other way: now, if it is only just stopping.
    if ac.mode == other:
        stopped = now
    else:
        stopped = room.last_heating if other == "heat" else room.last_cooling
    switch_at = stopped + room.settings.switch_wait
    skipped = room.switch_now_at is not None and room.switch_now_at >= stopped
    if now < switch_at and not skipped:
        return wanted, switch_at
    return wanted, None


def _fan_only_suits(room: Room, gap: float, comfortable: ComfortableRange) -> bool:
    """Whether air movement alone can make the room feel inside the comfortable range."""
    return (
        "fan_only" in room.ac.modes
        and room.humidity is not None
        and room.humidity < FAN_ONLY_HUMIDITY_LIMIT
        and gap - comfortable.cool_over <= (room.fan_reach or (0.0,))[-1]
    )


def _setpoint(
    room: Room, gap: float, close: bool, running: str, switching: bool
) -> float | None:
    """The AC's setpoint, worked out from its own reading.

    The AC regulates its own sensor, so to move the room by the gap its sensor has to
    move by the gap too: the setpoint is the AC's reading less the gap. While the room
    is on one side of the target the setpoint only moves one way, so a reading that
    jitters doesn't send the AC a command each time.
    """
    ac = room.ac
    if running not in OTHER_WAY:
        return None
    reading = room.target if ac.temperature is None else ac.temperature
    wanted = reading - gap
    if not close or switching:
        setpoint = _clamp_to_ac(ac, wanted)
    elif room.mode == "auto" and (gap > 0) == (running == "cool") and gap != 0:
        # Close to the target but short of it, where Auto turns the AC off.
        # Rounded on past the AC's reading, so the AC doesn't stop before it.
        step = math.floor(wanted / ac.step) if gap > 0 else math.ceil(wanted / ac.step)
        setpoint = _clamp_to_ac(ac, step * ac.step)
    else:
        return None
    if not switching:
        setpoint = min(ac.setpoint, setpoint) if gap > 0 else max(ac.setpoint, setpoint)
    return None if setpoint == ac.setpoint else setpoint


def _fan_speed(
    room: Room, gap: float, comfortable: ComfortableRange, mode: str
) -> str | None:
    """The fan speed to set when Local Warming manages the fan.

    Chosen from how the room feels in still air, like everything else here, so the
    fan's own effect on how the room feels never changes the answer. The one
    exception is the speed on fan only (_fan_only_speed).
    """
    speeds = room.ac.fan_speeds
    if room.fan_mode != "auto":
        # A held speed is sent again whenever the AC isn't on it.
        return None if room.ac.fan_speed == room.fan_mode else room.fan_mode
    if not speeds:
        return None
    if comfortable.close(gap):
        speed = speeds[0]
    elif mode == "fan_only":
        speed = _fan_only_speed(room, gap, comfortable)
    elif abs(gap) > FAN_HIGHEST_BEYOND:
        speed = speeds[-1]
    elif (
        mode == "cool"
        and room.humidity is not None
        and room.humidity > FAN_DRYING_HUMIDITY
    ):
        speed = speeds[0]  # the lowest dries the air better while cooling
    else:
        speed = speeds[(len(speeds) - 1) // 2]
    return None if speed == room.ac.fan_speed else speed


def _fan_only_speed(room: Room, gap: float, comfortable: ComfortableRange) -> str:
    """The lowest speed whose air movement is enough, for a room not close to its target.

    Unlike the rest, this goes by how the room feels with the fan on: moving air is
    all fan only has. The speed the AC is on stays while the room feels close to the
    target with it, so a reading that moves a little doesn't change the speed. When it
    doesn't, the lowest speed that brings the room close to the target is chosen, or
    the highest when none can. It goes by close to the target and not by the
    comfortable range, which moves with the room's trend: a trend that sits on the
    line would change the speed each time it turned.
    """
    speeds = room.ac.fan_speeds
    reach = dict(zip(speeds, room.fan_reach, strict=True))
    on = room.ac.fan_speed
    if on in reach and comfortable.close(gap - reach[on]):
        return on
    enough = (speed for speed in speeds if gap - reach[speed] <= comfortable.near)
    return next(enough, speeds[-1])


def _clamp_to_ac(ac: Ac, value: float) -> float:
    return max(ac.min_setpoint, min(ac.max_setpoint, _round_to_step(value, ac.step)))


def _round_to_step(value: float, step: float) -> float:
    """Round to the AC's step, halves away from zero."""
    return math.copysign(math.floor(abs(value) / step + 0.5) * step, value)
