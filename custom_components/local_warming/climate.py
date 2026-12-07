"""The room's thermostat: the one number family members see and set."""

from typing import Any

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_FAN_MODE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_STEP,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LocalWarmingConfigEntry
from .entity import RoomEntity
from .room import FAN_AUTO, RoomRunner


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LocalWarmingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for room_id, room in entry.runtime_data.rooms.items():
        async_add_entities([Thermostat(room)], config_subentry_id=room_id)


class Thermostat(RoomEntity, ClimateEntity):
    """Target: what the room should feel like. Current temperature: what it feels like now.

    With Local Warming off for the room, it shows and sets the AC as it is."""

    _attr_name = None  # named after the room's device
    _attr_translation_key = "thermostat"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, room: RoomRunner) -> None:
        super().__init__(room, "thermostat")

    def _ac(self, attribute: str) -> Any:
        """One of the AC's own attributes, in °C where it's a temperature.

        None while the AC hasn't loaded yet, such as just after a restart."""
        ac = self.room.ac_state
        return ac.attributes.get(attribute) if ac else None

    def _ac_celsius(self, attribute: str) -> float | None:
        value = self._ac(attribute)
        return None if value is None else self.room.celsius_from_ha(value)

    @property
    def available(self) -> bool:
        return self.room.ac_available

    @property
    def min_temp(self) -> float:
        if not self.room.in_control:
            return self._ac_celsius(ATTR_MIN_TEMP)
        return self.room.settings["target_min"]

    @property
    def max_temp(self) -> float:
        if not self.room.in_control:
            return self._ac_celsius(ATTR_MAX_TEMP)
        return self.room.settings["target_max"]

    @property
    def target_temperature_step(self) -> float:
        return self._ac(ATTR_TARGET_TEMP_STEP) if not self.room.in_control else 0.5

    @property
    def native_target_temperature(self) -> float | None:
        if not self.room.in_control:
            return self._ac_celsius(ATTR_TEMPERATURE)
        return self.room.target

    @property
    def native_current_temperature(self) -> float | None:
        if not self.room.in_control:
            return self._ac_celsius(ATTR_CURRENT_TEMPERATURE)
        return self.room.feels_like

    @property
    def current_humidity(self) -> float | None:
        return self.room.humidity

    @property
    def hvac_modes(self) -> list[HVACMode]:
        if not self.room.in_control:
            return [
                HVACMode(self.room.ac_mode_as_thermostat(mode))
                for mode in self._ac(ATTR_HVAC_MODES) or []
            ]
        return [
            HVACMode.OFF,
            HVACMode.AUTO,
            *(HVACMode(mode) for mode in self.room.ac_modes),
        ]

    @property
    def hvac_mode(self) -> HVACMode:
        if not self.room.in_control:
            return HVACMode(self.room.ac_mode_as_thermostat(self.room.ac_state.state))
        return HVACMode(self.room.mode)

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.room.away:
            return HVACAction.OFF  # Auto, with the AC off until someone's home
        ac = self.room.ac_state
        return ac.attributes.get(ATTR_HVAC_ACTION) if ac else None

    @property
    def fan_modes(self) -> list[str]:
        return [FAN_AUTO, *self.room.ac_fan_speeds]

    @property
    def fan_mode(self) -> str:
        if not self.room.in_control:
            speed = self._ac(ATTR_FAN_MODE)
            return speed if speed in self.room.ac_fan_speeds else FAN_AUTO
        return self.room.fan_mode

    async def async_set_temperature(self, **kwargs: Any) -> None:
        await self.room.async_set_target(kwargs[ATTR_TEMPERATURE], self._context)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self.room.async_set_mode(str(hvac_mode), self._context)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        await self.room.async_set_fan_mode(fan_mode, self._context)

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.AUTO)
