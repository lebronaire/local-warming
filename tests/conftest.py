"""Shared fixtures: a fake AC, room sensors and a house with one room."""

from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockPlatform,
    async_fire_time_changed,
    mock_integration,
    mock_platform,
)

from custom_components.local_warming.climate import Thermostat
from custom_components.local_warming.const import DEFAULTS, DOMAIN, SUBENTRY_ROOM

if not hasattr(ClimateEntity, "native_temperature_unit"):
    # The test harness lags behind: it runs Home Assistant 2026.10, before climate entities
    # got native temperatures in 2026.11. Serve the old names from the new ones until it
    # catches up.
    Thermostat.temperature_unit = property(
        lambda self: self._attr_native_temperature_unit
    )
    Thermostat.target_temperature = property(
        lambda self: self.native_target_temperature
    )
    Thermostat.current_temperature = property(
        lambda self: self.native_current_temperature
    )

AC = "climate.fake_ac"
TEMP = "sensor.room_temperature"
HUMIDITY = "sensor.room_humidity"
OUTDOOR = "sensor.outdoor_temperature"
OUTDOOR_HUMIDITY = "sensor.outdoor_humidity"
FAKE = "fake"
# The one room's own entities.
THERMOSTAT = "climate.living_room_local_warming"
STATUS = "sensor.living_room_local_warming_status"
CONTROL = "switch.living_room_local_warming_enabled"
RESUME = "button.living_room_local_warming_resume"
SWITCH_NOW = "button.living_room_local_warming_switch_now"
# Room overrides for a bedroom where the AC's fan reaches people strongly.
STRONG_FAN = {"top_air_speed": 0.3, "activity": 0.8}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@pytest.fixture(autouse=True)
def no_recorder():
    """Statistics come from the recorder; tests that need it say so."""
    with patch("custom_components.local_warming.house.get_instance") as get_instance:
        yield get_instance


class FakeAc(ClimateEntity):
    """An AC that does what it's told, unless told to fail or to round."""

    _attr_name = "Fake AC"
    _attr_should_poll = False
    _attr_unique_id = "fake_ac"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.FAN_MODE
    )
    _attr_target_temperature_step = 1
    _attr_min_temp = 16
    _attr_max_temp = 30

    def __init__(self) -> None:
        self._attr_hvac_modes = [
            HVACMode.OFF,
            HVACMode.HEAT,
            HVACMode.COOL,
            HVACMode.FAN_ONLY,
        ]
        self._attr_fan_modes = ["auto", "low", "medium", "high"]
        self._attr_hvac_mode = HVACMode.COOL
        self._attr_hvac_action = HVACAction.COOLING
        self._attr_target_temperature = 24
        self._attr_fan_mode = "low"
        self.fail = False
        # Like a real AC that reports a wider range than it takes: it shows the
        # number it was sent, then goes back to the nearest it accepts.
        self.lowest: float | None = None
        self.highest: float | None = None
        self.calls: list[tuple[str, Any]] = []

    def _check(self, name: str, value: Any) -> None:
        self.calls.append((name, value))
        if self.fail:
            raise HomeAssistantError("AC offline")

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self._check("mode", hvac_mode)
        self._attr_hvac_mode = hvac_mode
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        self._check("setpoint", kwargs[ATTR_TEMPERATURE])
        self._attr_target_temperature = kwargs[ATTR_TEMPERATURE]
        self.async_write_ha_state()
        held = self._attr_target_temperature
        if self.lowest is not None:
            held = max(self.lowest, held)
        if self.highest is not None:
            held = min(self.highest, held)
        if held != self._attr_target_temperature:
            self._attr_target_temperature = held
            self.async_write_ha_state()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        self._check("fan", fan_mode)
        self._attr_fan_mode = fan_mode
        self.async_write_ha_state()

    def remote(self, **changes: Any) -> None:
        """Someone uses the AC's remote."""
        for key, value in changes.items():
            setattr(self, f"_attr_{key}", value)
        self.async_set_context(Context())
        self.async_write_ha_state()


@pytest.fixture
async def fake_ac(hass: HomeAssistant) -> FakeAc:
    ac = FakeAc()

    async def setup_platform(hass, config, add, discovery_info=None) -> None:
        add([ac])

    mock_integration(hass, MockModule(FAKE))
    mock_platform(
        hass, f"{FAKE}.climate", MockPlatform(async_setup_platform=setup_platform)
    )
    assert await async_setup_component(hass, "climate", {"climate": {"platform": FAKE}})
    await hass.async_block_till_done()
    return ac


def set_sensors(hass: HomeAssistant, temperature: Any = 22, humidity: Any = 50) -> None:
    hass.states.async_set(
        TEMP,
        str(temperature),
        {"unit_of_measurement": "°C", "device_class": "temperature"},
    )
    hass.states.async_set(HUMIDITY, str(humidity), {"unit_of_measurement": "%"})


def room_data(**changes: Any) -> dict[str, Any]:
    return {
        "name": "Living room",
        "ac": AC,
        "temperature_sensors": [TEMP],
        "humidity_sensors": [HUMIDITY],
        "fan_speeds": {"low": "low", "medium": "medium", "high": "high"},
        "overrides": {},
    } | changes


def make_entry(
    data: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    rooms: list[dict[str, Any]] | None = None,
    minor_version: int = 2,
) -> MockConfigEntry:
    rooms = [room_data()] if rooms is None else rooms
    return MockConfigEntry(
        domain=DOMAIN,
        title="Home",
        minor_version=minor_version,
        data=data or {},
        options=DEFAULTS if options is None else options,
        subentries_data=[
            ConfigSubentryData(
                data=room,
                subentry_type=SUBENTRY_ROOM,
                title=room["name"],
                unique_id=None,
            )
            for room in rooms
        ],
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def where(hass: HomeAssistant, **people: str) -> None:
    """Where each person is: where(hass, anna="home", ben="not_home")."""
    for name, state in people.items():
        hass.states.async_set(f"person.{name}", state)


def set_outdoor(hass: HomeAssistant, temperature: Any) -> None:
    hass.states.async_set(OUTDOOR, str(temperature), {"unit_of_measurement": "°C"})


def use_fahrenheit(hass: HomeAssistant, fake_ac: FakeAc) -> None:
    """A °F house, its room at 75.2 °F (24 °C), and an AC with no step of its own."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    fake_ac._attr_target_temperature_step = None
    fake_ac.async_write_ha_state()
    hass.states.async_set(TEMP, "75.2", {"unit_of_measurement": "°F"})
    hass.states.async_set(HUMIDITY, "65")


@pytest.fixture
async def room(hass: HomeAssistant, fake_ac: FakeAc) -> MockConfigEntry:
    """A comfortable room: target 24 from the AC, feels-like about 24, humid enough not to use fan only."""
    set_sensors(hass, temperature=23.5, humidity=65)
    entry = await setup_entry(hass, make_entry())
    fake_ac.calls.clear()
    return entry


def only(entry: MockConfigEntry):
    """The house's one room, running."""
    (runner,) = entry.runtime_data.rooms.values()
    return runner


def thermostat(hass: HomeAssistant):
    return hass.states.get(THERMOSTAT)


async def tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: float
) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def call(
    hass: HomeAssistant, service: str, context: Context | None = None, **data: Any
) -> None:
    """A service on the room's thermostat, as a card or voice would call it."""
    await hass.services.async_call(
        "climate",
        service,
        {"entity_id": THERMOSTAT, **data},
        blocking=True,
        context=context,
    )


async def set_target(
    hass: HomeAssistant, value: float, context: Context | None = None
) -> None:
    await call(hass, "set_temperature", context, temperature=value)


async def set_mode(hass: HomeAssistant, mode: str) -> None:
    await call(hass, "set_hvac_mode", hvac_mode=mode)


async def set_fan(hass: HomeAssistant, fan: str) -> None:
    await call(hass, "set_fan_mode", fan_mode=fan)


async def turn(hass: HomeAssistant, on: bool) -> None:
    """Local Warming on or off for the room."""
    service = "turn_on" if on else "turn_off"
    await hass.services.async_call(
        "switch", service, {"entity_id": CONTROL}, blocking=True
    )


async def press(hass: HomeAssistant, button: str) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": button}, blocking=True
    )
