"""The house: the running outdoor average behind the outdoor shift."""

import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.weather import (
    ATTR_WEATHER_HUMIDITY,
    ATTR_WEATHER_TEMPERATURE,
    ATTR_WEATHER_TEMPERATURE_UNIT,
)
from homeassistant.components.weather import (
    DOMAIN as WEATHER_DOMAIN,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfTemperature
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from . import comfort
from .const import CONF_OUTDOOR_HUMIDITY, CONF_OUTDOOR_TEMPERATURE, CONF_PEOPLE, DOMAIN

SAMPLE_INTERVAL = timedelta(minutes=10)
SEED_DAYS = 30


def celsius(hass: HomeAssistant, state: State | None) -> float | None:
    """A temperature sensor's or weather forecast's reading in °C, or None without one."""
    # By its id: a state from Home Assistant's history has no domain of its own.
    if state is not None and state.entity_id.startswith(f"{WEATHER_DOMAIN}."):
        number = _weather_value(state, ATTR_WEATHER_TEMPERATURE)
        unit = state.attributes.get(ATTR_WEATHER_TEMPERATURE_UNIT)
    else:
        number = reading(state)
        unit = state.attributes.get("unit_of_measurement") if state else None
    if number is None:
        return None
    unit = unit or hass.config.units.temperature_unit
    return TemperatureConverter.convert(number, unit, UnitOfTemperature.CELSIUS)


def humidity(state: State | None) -> float | None:
    """A humidity sensor's or weather forecast's reading, or None without one."""
    if state is not None and state.domain == WEATHER_DOMAIN:
        return _weather_value(state, ATTR_WEATHER_HUMIDITY)
    return reading(state)


def _weather_value(state: State, attribute: str) -> float | None:
    """A weather integration's current reading."""
    if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    return _number(state.attributes.get(attribute))


def reading(state: State | None) -> float | None:
    """A sensor's numeric reading, or None when unavailable or not a number."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    return _number(state.state)


def _number(value: Any) -> float | None:
    """A real number, or None: inf and nan would send the AC somewhere it shouldn't go."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if math.isfinite(number) else None


class House:
    """Keeps the running outdoor average, from recorder statistics and live readings."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.outdoor_temperature: str | None = entry.data.get(CONF_OUTDOOR_TEMPERATURE)
        self.outdoor_humidity: str | None = entry.data.get(CONF_OUTDOOR_HUMIDITY)
        self.people: list[str] = entry.data.get(CONF_PEOPLE, [])
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.house")
        self._data: dict[str, Any] = {}
        self._listeners: list[Callable[[], None]] = []

    @property
    def running_average(self) -> float | None:
        return self._data.get("running_average")

    @property
    def known_rooms(self) -> list[str]:
        return self._data.get("rooms", [])

    async def async_start(self) -> Callable[[], None] | None:
        """Load saved state, seed the average if needed and start sampling."""
        self._data = await self._store.async_load() or {}
        if self.outdoor_temperature is None:
            self._data.pop("running_average", None)
            return None
        if self._data.get("sensor") != self.outdoor_temperature:
            self._data = {"rooms": self.known_rooms, "sensor": self.outdoor_temperature}
            means = await self._daily_means_from_statistics()
            if means:
                self._data["running_average"] = comfort.seed_running_average(means)
        self._sample()
        return async_track_time_interval(self.hass, self._on_interval, SAMPLE_INTERVAL)

    async def async_set_rooms(self, room_ids: list[str]) -> list[str]:
        """Record which rooms exist; return the ones removed since last time."""
        removed = [room for room in self.known_rooms if room not in room_ids]
        self._data["rooms"] = room_ids
        await self._store.async_save(self._data)
        return removed

    async def async_stop(self) -> None:
        await self._store.async_save(self._data)

    @callback
    def _on_interval(self, _now: datetime) -> None:
        self._sample()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def _daily_means_from_statistics(self) -> list[float]:
        """Daily means of the outdoor sensor over the last complete days, oldest first."""
        if "recorder" not in self.hass.config.components:
            return []
        today = dt_util.start_of_local_day()
        stats = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            today - timedelta(days=SEED_DAYS),
            today,
            {self.outdoor_temperature},
            "day",
            {"temperature": UnitOfTemperature.CELSIUS},
            {"mean"},
        )
        rows = stats.get(self.outdoor_temperature, [])
        return [row["mean"] for row in rows if row.get("mean") is not None]

    @callback
    def _sample(self) -> None:
        """Add the current outdoor reading to today's mean; roll the average at a new day."""
        before = self.running_average
        today = dt_util.now().date().isoformat()
        if self._data.get("day") != today:
            if self._data.get("count"):
                mean = self._data["sum"] / self._data["count"]
                previous = self.running_average
                self._data["running_average"] = (
                    mean
                    if previous is None
                    else comfort.next_running_average(previous, mean)
                )
            self._data |= {"day": today, "sum": 0.0, "count": 0}
        temperature = celsius(self.hass, self.hass.states.get(self.outdoor_temperature))
        if temperature is not None:
            if self.running_average is None:
                self._data["running_average"] = (
                    temperature  # no history: start from now
                )
            self._data["sum"] += temperature
            self._data["count"] += 1
        self._store.async_delay_save(lambda: self._data, 5)
        if self.running_average != before:  # rooms only need telling when it moved
            for listener in list(self._listeners):
                listener()
