"""°C inside, the house's own units at the edges."""

from typing import Any

from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import (
    TemperatureConverter,
    TemperatureDeltaConverter,
)

from .const import SETTINGS, Kind, Setting

CELSIUS, FAHRENHEIT = UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT


def uses_fahrenheit(hass: HomeAssistant) -> bool:
    return hass.config.units.temperature_unit == FAHRENHEIT


def to_display(hass: HomeAssistant, setting: Setting, value: Any) -> Any:
    """A stored value in the units the house shows."""
    if not uses_fahrenheit(hass):
        return value
    if setting.kind is Kind.TEMPERATURE:
        return round(TemperatureConverter.convert(value, CELSIUS, FAHRENHEIT), 1)
    if setting.kind is Kind.DELTA:
        return round(TemperatureDeltaConverter.convert(value, CELSIUS, FAHRENHEIT), 1)
    return value


def from_display(hass: HomeAssistant, setting: Setting, value: Any) -> Any:
    """A value the user entered, in the units Local Warming stores."""
    if not uses_fahrenheit(hass):
        return value
    if setting.kind is Kind.TEMPERATURE:
        return round(TemperatureConverter.convert(value, FAHRENHEIT, CELSIUS), 2)
    if setting.kind is Kind.DELTA:
        return round(TemperatureDeltaConverter.convert(value, FAHRENHEIT, CELSIUS), 2)
    return value


def house_temperature(hass: HomeAssistant, value: float | None) -> float | None:
    """A °C temperature in the house's own units, to one decimal place."""
    if value is None:
        return None
    if uses_fahrenheit(hass):
        value = TemperatureConverter.convert(value, CELSIUS, FAHRENHEIT)
    return round(value, 1)


def temperature(hass: HomeAssistant, value: float | None) -> str | None:
    """A °C temperature as the house reads it: 21.8°."""
    value = house_temperature(hass, value)
    return None if value is None else f"{value:g}°"


def difference(hass: HomeAssistant, value: float) -> str:
    """A °C temperature difference as the house reads it: 0.5°."""
    if uses_fahrenheit(hass):
        value = TemperatureDeltaConverter.convert(value, CELSIUS, FAHRENHEIT)
    return f"{round(value, 1):g}°"


def defaults(hass: HomeAssistant) -> dict[str, Any]:
    """A new house's settings: round numbers in the house's own units, stored in °C."""
    fahrenheit = uses_fahrenheit(hass)
    return {
        setting.key: from_display(hass, setting, setting.fahrenheit[0])
        if fahrenheit and setting.fahrenheit
        else setting.default
        for setting in SETTINGS
    }


def limits(hass: HomeAssistant, setting: Setting) -> tuple[float, float, float]:
    """A setting's minimum, maximum and step, in the units the house shows."""
    if uses_fahrenheit(hass) and setting.fahrenheit:
        return setting.fahrenheit[1:]
    return setting.minimum, setting.maximum, setting.step
