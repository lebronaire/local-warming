"""Installing Local Warming asks no questions; everything else is in the panel."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from custom_components.local_warming.const import DEFAULTS, DOMAIN

from .conftest import make_entry, setup_entry


async def test_installing_creates_the_house_with_local_warming_defaults(
    hass: HomeAssistant,
):
    hass.config.location_name = "65 Example St"
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "65 Example St"
    assert result["data"] == {}
    assert result["options"] == DEFAULTS


async def test_a_fahrenheit_house_gets_round_fahrenheit_defaults(hass: HomeAssistant):
    hass.config.units = US_CUSTOMARY_SYSTEM
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    options = result["options"]
    # Stored in °C: 60°F, 82°F, ±1°F, 68°F, 4°F.
    assert options["target_min"] == 15.56
    assert options["target_max"] == 27.78
    assert options["warm_cool_over"] == options["cold_heat_under"] == 0.56
    assert options["warm_heat_under"] == options["cold_cool_over"] == 2.22
    assert options["shift_zero_point"] == 20.0
    assert options["shift_cap"] == 2.22
    assert options["shift_strength"] == DEFAULTS["shift_strength"]  # not a temperature
    assert options["switch_wait"] == DEFAULTS["switch_wait"]


async def test_only_one_house(hass: HomeAssistant):
    await setup_entry(hass, make_entry(rooms=[]))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
