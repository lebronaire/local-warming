"""Room simulator: a simple thermal room and AC, controlled by comfort.py and controller.py
for simulated hours.

The model is deliberately crude. It checks that control settles and stays calm, not that
the numbers match a real house:
- The room drifts toward the outdoor temperature.
- The AC regulates its own sensor, mounted high where the air is 1 °C warmer than the room,
  with an on/off compressor and half-degree hysteresis. Higher fan speeds move more heat.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.local_warming import comfort, controller

START = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
LONG_AGO = START - timedelta(days=1)
FAN_SPEEDS = ("low", "medium", "high")
FAN_POWER = {"low": 0.6, "medium": 0.8, "high": 1.0}
AC_SENSOR_OFFSET = 1.0  # °C warmer at the AC than where people sit
LEAK = 0.003  # share of the indoor–outdoor gap the room gains each minute (about 5.5 h)
AC_POWER = 0.08  # °C per minute at the highest fan speed, about 5 °C an hour
HUMIDITY = 55.0
TOP_AIR_SPEED = 0.2


@dataclass
class Simulation:
    room_temperature: float
    outdoor: float
    target: float
    ac_mode: str = "off"
    setpoint: float = 24.0
    fan_speed: str = "low"
    compressor_on: bool = False
    last_seen: dict[str, datetime] = field(
        default_factory=lambda: {"last_heating": LONG_AGO, "last_cooling": LONG_AGO}
    )
    fan_only_since: datetime | None = None
    # Feels-like over the last half hour, kept as a room keeps it.
    readings: tuple[tuple[datetime, float], ...] = ()
    minutes: int = 0  # run so far
    log: list[dict] = field(default_factory=list)

    def feels_like(self, fan_speed: str) -> float:
        v = comfort.air_speed(FAN_SPEEDS, fan_speed, TOP_AIR_SPEED)
        return comfort.feels_like(self.room_temperature, HUMIDITY, v, 0.7, 1.1, 0.0)

    def step(self, now: datetime) -> None:
        # Control goes by still air, the number people see. What people feel has the
        # fan in it while the AC runs: that is what the room is judged by below.
        feels = self.feels_like("low")
        felt = feels if self.ac_mode == "off" else self.feels_like(self.fan_speed)
        if self.ac_mode in ("heat", "cool"):
            self.last_seen[f"last_{self.ac_mode}ing"] = now
        if self.ac_mode != "fan_only":
            self.fan_only_since = None
        elif self.fan_only_since is None:
            self.fan_only_since = now
        self.readings = controller.note_reading(
            self.readings, now, feels, self.ac_mode not in ("heat", "cool")
        )
        room = controller.Room(
            target=self.target,
            feels_like=feels,
            humidity=HUMIDITY,
            mode="auto",
            fan_mode="auto",
            ac=controller.Ac(
                mode=self.ac_mode,
                setpoint=self.setpoint,
                fan_speed=self.fan_speed,
                modes=frozenset({"heat", "cool", "fan_only"}),
                fan_speeds=FAN_SPEEDS,
                step=1.0,
                min_setpoint=16,
                max_setpoint=30,
                temperature=self.room_temperature + AC_SENSOR_OFFSET,
            ),
            fan_reach=tuple(feels - self.feels_like(speed) for speed in FAN_SPEEDS),
            fan_only_since=self.fan_only_since,
            readings=self.readings,
            **self.last_seen,
        )
        decision = controller.decide(room, now)
        if decision.mode is not None:
            self.ac_mode = decision.mode
        if decision.setpoint is not None:
            self.setpoint = decision.setpoint
        if decision.fan_speed is not None:
            self.fan_speed = decision.fan_speed
        self.log.append(
            {
                "time": now,
                "feels_like": felt,
                "still_air": feels,
                "decision": decision,
                "mode": self.ac_mode,
            }
        )
        self._physics()

    def _physics(self) -> None:
        ac_sensor = self.room_temperature + AC_SENSOR_OFFSET
        if self.ac_mode == "cool":
            if ac_sensor > self.setpoint + 0.5:
                self.compressor_on = True
            elif ac_sensor < self.setpoint - 0.5:
                self.compressor_on = False
        elif self.ac_mode == "heat":
            if ac_sensor < self.setpoint - 0.5:
                self.compressor_on = True
            elif ac_sensor > self.setpoint + 0.5:
                self.compressor_on = False
        else:
            self.compressor_on = False
        power = AC_POWER * FAN_POWER[self.fan_speed] if self.compressor_on else 0.0
        direction = -1 if self.ac_mode == "cool" else 1
        self.room_temperature += (
            LEAK * (self.outdoor - self.room_temperature) + direction * power
        )

    def run(self, hours: float) -> None:
        for _ in range(round(hours * 60)):
            self.step(START + timedelta(minutes=self.minutes))
            self.minutes += 1

    def times_of(self, what: str) -> list[datetime]:
        return [
            entry["time"]
            for entry in self.log
            if getattr(entry["decision"], what) is not None
        ]


def share_inside_band(sim: Simulation, after: timedelta) -> float:
    settled = [entry for entry in sim.log if entry["time"] >= START + after]
    inside = [
        entry for entry in settled if abs(entry["feels_like"] - sim.target) <= 0.5
    ]
    return len(inside) / len(settled)


SCENARIOS = {
    "hot afternoon": {"room_temperature": 29, "outdoor": 34, "target": 23},
    "cold night": {"room_temperature": 16, "outdoor": 6, "target": 21},
    "mild day, slightly warm": {"room_temperature": 24, "outdoor": 24, "target": 23},
}


@pytest.fixture(scope="module", params=list(SCENARIOS), ids=list(SCENARIOS))
def sim(request) -> Simulation:
    """Six hours of each scenario, run once: the tests only read its log."""
    simulation = Simulation(**SCENARIOS[request.param])
    simulation.run(hours=6)
    return simulation


def test_settles_near_the_target(sim):
    """An on/off compressor on 1 °C steps swings the room about 1 °C, wider than the band,
    so: mostly inside the band, and never more than 1 °C off once settled."""
    settled = [
        entry for entry in sim.log if entry["time"] >= START + timedelta(hours=2)
    ]
    # On the mild day, fan only runs out of time and the AC cools a room 0.5 °C too
    # warm. Its 1 °C steps barely start the compressor for so little, so the room
    # sits a few hundredths outside the band for most of an hour.
    assert share_inside_band(sim, after=timedelta(hours=2)) >= 0.75
    assert all(abs(entry["feels_like"] - sim.target) <= 1.0 for entry in settled)


def test_makes_few_changes_to_the_ac(sim):
    """Nothing is rate limited, so calm has to come from the decisions themselves."""
    late = START + timedelta(hours=2)
    for what in ("mode", "setpoint", "fan_speed"):
        assert len([time for time in sim.times_of(what) if time >= late]) <= 12, what
    # Off at the target and on again outside the band: the compressor starts about
    # once an hour on the hottest day here.
    starts = [e for e in sim.log if e["decision"].mode in ("heat", "cool")]
    assert len(starts) <= 6


def test_switches_mode_only_the_way_the_target_needs(sim):
    for entry in sim.log:
        gap = entry["still_air"] - sim.target
        if entry["decision"].mode == "heat":
            assert gap < -0.5
        elif entry["decision"].mode in ("cool", "fan_only"):
            assert gap > 0.5


def test_waits_between_heating_and_cooling():
    """Turned up while cooling: the AC goes off at once and heats only after the wait."""
    sim = Simulation(room_temperature=27, outdoor=20, target=23)
    sim.run(hours=10 / 60)
    assert sim.ac_mode == "cool"
    sim.target = 29
    sim.run(hours=1)
    changes = [
        (entry["time"] - START, entry["decision"].mode)
        for entry in sim.log
        if entry["decision"].mode is not None
    ]
    assert changes[:3] == [
        (timedelta(0), "cool"),
        (timedelta(minutes=10), "off"),
        (timedelta(minutes=15), "heat"),
    ]


# --- Heading back ---


def modes_sent(sim: Simulation) -> list[str]:
    return [entry["decision"].mode for entry in sim.log if entry["decision"].mode]


def test_a_room_just_cooled_on_a_hot_day_is_not_heated():
    """Cooled to 23, then the target goes up a degree. It is 34 outside: the room
    warms up by itself."""
    sim = Simulation(room_temperature=29, outdoor=34, target=23)
    sim.run(hours=2)
    sim.target = 24
    sim.run(hours=4)
    assert "heat" not in modes_sent(sim)
    settled = [
        entry for entry in sim.log if entry["time"] >= START + timedelta(hours=4)
    ]
    assert all(abs(entry["feels_like"] - sim.target) <= 1.0 for entry in settled)


def test_a_room_the_winter_sun_warmed_is_left_to_cool_down():
    """A degree over its target and warmer still 20 minutes ago, with 10 outside: it
    cools by itself, and is heated once it is cold."""
    was = (START - timedelta(minutes=20), 26.0)
    sim = Simulation(room_temperature=24, outdoor=10, target=23, readings=(was,))
    sim.run(hours=6)
    assert set(modes_sent(sim)) == {"heat", "off"}
    heated = [
        e["still_air"] - sim.target for e in sim.log if e["decision"].mode == "heat"
    ]
    assert all(gap < -0.5 for gap in heated)
