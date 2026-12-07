"""The house: running outdoor average, the outdoor shift, restarts and removing rooms."""

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import Context
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.local_warming.const import DEFAULTS

from .conftest import (
    OUTDOOR,
    OUTDOOR_HUMIDITY,
    make_entry,
    only,
    room_data,
    set_mode,
    set_outdoor,
    set_sensors,
    set_target,
    setup_entry,
    thermostat,
    tick,
)

ADJUSTMENT = "sensor.living_room_local_warming_outdoor_adjustment"


async def test_without_history_the_average_starts_at_the_current_reading(hass, fake_ac):
    set_sensors(hass)
    set_outdoor(hass, 30)
    hass.states.async_set(OUTDOOR_HUMIDITY, "40")
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    assert entry.runtime_data.house.running_average == 30
    # 0.15 × (30 − 20) = 1.5
    assert float(hass.states.get(ADJUSTMENT).state) == pytest.approx(1.5)


async def test_a_weather_forecast_can_be_the_outdoor_source(hass, fake_ac):
    """Most houses have no outdoor sensor; a weather integration's current reading works too."""
    set_sensors(hass)
    hass.states.async_set(
        "weather.home", "sunny", {"temperature": 86, "temperature_unit": "°F"}
    )
    entry = await setup_entry(
        hass, make_entry(data={"outdoor_temperature": "weather.home"})
    )
    assert entry.runtime_data.house.running_average == pytest.approx(30)


async def test_changes_record_the_weather_forecasts_temperature_and_humidity(
    hass, fake_ac
):
    set_sensors(hass)
    hass.states.async_set(
        "weather.home",
        "sunny",
        {"temperature": 30, "temperature_unit": "°C", "humidity": 59},
    )
    data = {"outdoor_temperature": "weather.home", "outdoor_humidity": "weather.home"}
    entry = await setup_entry(hass, make_entry(data=data))
    await set_target(hass, 23)
    room = only(entry)
    record = room.history.records[-1]
    assert record["outdoor_temperature"] == 30
    assert record["outdoor_humidity"] == 59


@pytest.mark.parametrize(
    ("state", "attributes"),
    [
        ("unavailable", {"temperature": 25}),
        ("sunny", {}),
        ("sunny", {"temperature": None}),
    ],
)
async def test_a_weather_forecast_without_a_temperature_gives_no_reading(
    hass, fake_ac, state, attributes
):
    set_sensors(hass)
    hass.states.async_set("weather.home", state, attributes)
    entry = await setup_entry(
        hass, make_entry(data={"outdoor_temperature": "weather.home"})
    )
    assert entry.runtime_data.house.running_average is None


async def test_shift_can_be_switched_off_for_a_room(hass, fake_ac):
    set_sensors(hass)
    set_outdoor(hass, 30)
    rooms = [room_data(overrides={"outdoor_shift": False})]
    await setup_entry(
        hass, make_entry(data={"outdoor_temperature": OUTDOOR}, rooms=rooms)
    )
    assert float(hass.states.get(ADJUSTMENT).state) == 0


async def test_average_is_seeded_from_recorder_statistics(hass, fake_ac, no_recorder):
    set_sensors(hass)
    set_outdoor(hass, "unavailable")
    hass.config.components.add("recorder")

    async def executor_job(*args):
        return {OUTDOOR: [{"mean": 10.0}, {"mean": None}, {"mean": 20.0}]}

    no_recorder.return_value = MagicMock(async_add_executor_job=executor_job)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    # 0.2 × 20 + 0.8 × 10 = 12
    assert entry.runtime_data.house.running_average == pytest.approx(12)


async def test_new_day_rolls_yesterdays_mean_into_the_average(hass, fake_ac, freezer):
    freezer.move_to("2026-12-02 12:00:00+00:00")
    set_sensors(hass)
    set_outdoor(hass, 20)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    set_outdoor(hass, 30)
    await tick(hass, freezer, 10)
    assert entry.runtime_data.house.running_average == 20  # only once a day
    freezer.move_to("2026-12-03 12:05:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    # yesterday's mean (20 + 30) / 2 = 25; 0.2 × 25 + 0.8 × 20 = 21
    assert entry.runtime_data.house.running_average == pytest.approx(21)


async def test_restart_keeps_the_average_without_seeding_again(hass, fake_ac):
    set_sensors(hass)
    set_outdoor(hass, 30)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    set_outdoor(hass, 10)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.house.running_average == 30


async def test_removing_the_outdoor_sensor_drops_the_shift(hass, fake_ac):
    set_sensors(hass)
    set_outdoor(hass, 30)
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    hass.config_entries.async_update_entry(entry, data={})
    await hass.async_block_till_done()
    assert entry.runtime_data.house.running_average is None
    assert float(hass.states.get(ADJUSTMENT).state) == 0


async def test_restart_restores_the_room_without_a_direct_change(hass, fake_ac):
    set_sensors(hass)
    entry = await setup_entry(hass, make_entry())
    await set_target(hass, 23)
    await set_mode(hass, "cool")
    fake_ac.remote(target_temperature=18)  # changed while Home Assistant was down
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    state = thermostat(hass)
    assert state.attributes[ATTR_TEMPERATURE] == 23
    assert state.state == "cool"
    room = only(entry)
    assert [record["change"] for record in room.history.records] == ["target", "mode"]


async def test_removing_a_room_deletes_its_data(hass, fake_ac, hass_storage):
    set_sensors(hass)
    entry = await setup_entry(hass, make_entry())
    room_id = next(iter(entry.subentries))
    await set_target(hass, 23)
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=10)
    )  # let saves happen
    await hass.async_block_till_done()
    assert f"local_warming.history_{room_id}" in hass_storage
    hass.config_entries.async_remove_subentry(entry, room_id)
    await hass.async_block_till_done()
    assert f"local_warming.history_{room_id}" not in hass_storage
    assert f"local_warming.room_{room_id}" not in hass_storage


async def test_removing_the_house_deletes_everything(hass, fake_ac, hass_storage):
    set_sensors(hass)
    entry = await setup_entry(hass, make_entry())
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not [key for key in hass_storage if key.startswith("local_warming")]


async def test_new_room_without_saved_state_starts_off_when_the_ac_is_off(
    hass, fake_ac
):
    fake_ac.remote(hvac_mode="off")
    set_sensors(hass)
    await setup_entry(hass, make_entry())
    assert thermostat(hass).state == "off"


async def test_house_defaults_from_an_older_release_fill_in_new_settings(hass, fake_ac):
    set_sensors(hass)
    options = {key: value for key, value in DEFAULTS.items() if key != "switch_wait"}
    entry = await setup_entry(hass, make_entry(options=options))
    room = only(entry)
    assert room.settings["switch_wait"] == DEFAULTS["switch_wait"]


async def test_diagnostics_include_history(hass, fake_ac, hass_admin_user):
    set_sensors(hass)
    entry = await setup_entry(hass, make_entry(data={"people": ["person.anna"]}))
    await set_target(hass, 20, Context(user_id=hass_admin_user.id))
    await hass.async_block_till_done()  # the AC's reply: cooling, fan on high
    from custom_components.local_warming.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["rooms"]["Living room"]["history"][0]["target_after"] == 20
    assert diagnostics["house_defaults"] == DEFAULTS
    shown = diagnostics["rooms"]["Living room"]
    assert shown["feels_like"] == 22  # what people see, whatever the fan is doing
    # Who lives here and who changed what stay out of a download that gets shared.
    assert shown["history"][0]["user_id"] == "**REDACTED**"
    assert diagnostics["house"]["people"] == "**REDACTED**"


async def test_a_rooms_device_downloads_its_own_diagnostics(hass, fake_ac):
    set_sensors(hass)
    entry = await setup_entry(hass, make_entry())
    room = only(entry)
    from homeassistant.helpers import device_registry as dr

    from custom_components.local_warming.diagnostics import (
        async_get_device_diagnostics,
    )

    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier(
        ("local_warming", room.room_id), entry.entry_id
    )
    diagnostics = await async_get_device_diagnostics(hass, entry, device)
    assert diagnostics["house_defaults"] == DEFAULTS
    assert diagnostics["room"]["name"] == "Living room"
    assert diagnostics["room"]["target"] == room.target
    # A device left over from a removed room has no room to show.
    gone = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("local_warming", "gone")}
    )
    assert (await async_get_device_diagnostics(hass, entry, gone))["room"] is None


async def test_sampling_the_weather_only_checks_rooms_when_the_average_changes(
    hass, fake_ac, freezer
):
    freezer.move_to("2026-12-03 02:00:00+00:00")
    set_sensors(hass, temperature=23.5, humidity=65)  # comfortable: nothing waiting
    set_outdoor(hass, 20)  # no outdoor shift
    entry = await setup_entry(hass, make_entry(data={"outdoor_temperature": OUTDOOR}))
    room = only(entry)
    await hass.async_block_till_done()
    checks = room.checks
    for _ in range(3):
        await tick(hass, freezer, 10)
    assert room.checks == checks  # the same day, the same average
    freezer.move_to("2026-12-04 02:00:00+00:00")
    set_outdoor(hass, 30)
    await tick(hass, freezer, 10)  # a new day rolls yesterday's mean in
    assert room.checks > checks
    assert room.shift == pytest.approx(0.15 * (room.house.running_average - 20))
