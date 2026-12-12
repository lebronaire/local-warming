"""Constants and settings for Local Warming. Temperatures in °C, times in minutes unless noted."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

DOMAIN = "local_warming"
SUBENTRY_ROOM = "room"
EVENT_CHANGE = "local_warming_change"

# House data
CONF_OUTDOOR_TEMPERATURE = "outdoor_temperature"
CONF_OUTDOOR_HUMIDITY = "outdoor_humidity"
# House and room data: the people a room follows. A room without its own uses the house's.
CONF_PEOPLE = "people"

# Room data
CONF_AC = "ac"
CONF_TEMPERATURE_SENSORS = "temperature_sensors"
CONF_HUMIDITY_SENSORS = "humidity_sensors"
CONF_OVERRIDES = "overrides"
CONF_FAN_SPEEDS = "fan_speeds"  # the AC's fan speed names → Local Warming fan speeds

AIR_SPEED_BLOWING_ON_PEOPLE = 0.3  # m/s
# Everyday indoor clothing (clo). Not a setting: nobody can tell what to set it to.
CLOTHING = 0.7


class Kind(StrEnum):
    """How a setting is stored, shown and converted."""

    TEMPERATURE = (
        "temperature"  # a temperature, converted to °F where the house uses it
    )
    DELTA = "delta"  # a temperature difference, converted to °F degrees
    NUMBER = "number"
    MINUTES = "minutes"
    SWITCH = "switch"
    CHOICE = "choice"  # one of a few named values


@dataclass(frozen=True)
class Setting:
    key: str
    default: Any
    kind: Kind
    group: (
        str  # the settings card it shows in: comfort, ac, people, outdoor or advanced
    )
    minimum: float = 0
    maximum: float = 100
    step: float = 0.1
    label: str = ""
    help: str = ""
    options: tuple[tuple[Any, str], ...] = ()  # (value, name) for a choice
    # A temperature setting's own default, minimum, maximum and step in °F, chosen
    # to be round numbers there rather than converted from °C.
    fahrenheit: tuple[float, float, float, float] | None = None
    # Shown on one row with another setting, under its own label: a range's low end
    # names its high end here.
    row_with: str = ""
    row_label: str = ""
    # Longer help, one paragraph each, behind a question mark.
    more: tuple[str, ...] = ()
    # Shown only while this switch setting is on: with it off, this does nothing.
    shown_when: str = ""


# Behind the question mark on Temperature range.
AC_RANGE_HELP = (
    "Home Assistant often shows a wider range than the AC really takes, so check on the AC itself.",
    "Lowest: set the AC to Cool on its remote or wall panel, then press down until it stops.",
    "Highest: set it to Heat, then press up until it stops.",
    "Or look it up in the AC's manual.",
    "Each AC can be different, so set this in each room's settings.",
    "If it's wrong, Local Warming notices when the AC won't take a temperature and stops asking for it. Getting it right saves those first changes the AC turns down.",
)

# Local Warming defaults, copied into a new house.
# fmt: off
SETTINGS: tuple[Setting, ...] = (
    Setting("warm_cool_over", 0.5, Kind.DELTA, "comfort", 0.3, 4, 0.1, "In warm weather, cool when over by", "How far over the target it can feel before cooling starts.", fahrenheit=(1, 0.5, 7, 0.5)),
    Setting("warm_heat_under", 2.0, Kind.DELTA, "comfort", 0.3, 4, 0.1, "In warm weather, heat when under by", "How far under the target it can feel before heating starts. A room a little cool warms up by itself.", fahrenheit=(4, 0.5, 7, 0.5)),
    Setting("cold_heat_under", 0.5, Kind.DELTA, "comfort", 0.3, 4, 0.1, "In cold weather, heat when under by", "How far under the target it can feel before heating starts.", fahrenheit=(1, 0.5, 7, 0.5)),
    Setting("cold_cool_over", 2.0, Kind.DELTA, "comfort", 0.3, 4, 0.1, "In cold weather, cool when over by", "How far over the target it can feel before cooling starts. A room a little warm cools down by itself.", fahrenheit=(4, 0.5, 7, 0.5)),
    Setting("activity", 1.1, Kind.CHOICE, "comfort", label="What people do here", options=((0.8, "Sleeping"), (1.1, "Sitting"), (1.4, "Moving about"))),
    Setting("target_min", 16.0, Kind.TEMPERATURE, "ac", 5, 35, 0.5, "Lowest temperature", "The lowest and highest Local Warming sets the AC, and the range anyone can pick. Check it on the AC itself.", fahrenheit=(60, 40, 95, 1), row_with="target_max", row_label="Temperature range", more=AC_RANGE_HELP),
    Setting("target_max", 28.0, Kind.TEMPERATURE, "ac", 5, 35, 0.5, "Highest temperature", fahrenheit=(82, 40, 95, 1)),
    Setting("away_after", 5, Kind.MINUTES, "people", 0, 120, 1, "Wait after everyone leaves", "The AC turns off once everyone has been away this long."),
    Setting("top_air_speed", 0.2, Kind.NUMBER, "advanced", 0.1, 1, 0.05, "Air speed at the highest fan speed", "Metres per second. 0.2 if the AC doesn't blow on people, 0.3 if it does.", ),
    Setting("outdoor_shift", True, Kind.SWITCH, "outdoor", label="Adjust for the weather", help="After hot days, rooms are kept a bit warmer; after cold days, a bit cooler."),
    Setting("shift_strength", 0.15, Kind.NUMBER, "outdoor", 0, 0.5, 0.01, "Strength", "Change inside for each 1° change outside. 0.15: 10° hotter outside, 1.5° warmer inside.", shown_when="outdoor_shift"),
    Setting("shift_zero_point", 20.0, Kind.TEMPERATURE, "outdoor", 0, 35, 0.5, "No adjustment at", "No change when the recent outside average is this. At or above it, the weather counts as warm.", fahrenheit=(68, 32, 95, 1)),
    Setting("shift_cap", 2.0, Kind.DELTA, "outdoor", 0, 5, 0.1, "Largest adjustment", "Never adjusts more than this, warmer or cooler.", fahrenheit=(4, 0, 9, 0.5), shown_when="outdoor_shift"),
    Setting("hot_outside_fan", True, Kind.SWITCH, "outdoor", label="Fan on hot days", help="In Auto, when it's hotter outside than the room feels, the AC runs its fan, even when the room feels right."),
    Setting("hot_outside_by", 2.0, Kind.DELTA, "outdoor", 0.5, 10, 0.5, "Hotter outside by", "The fan starts once it's this much hotter outside. It stops once it's a little less hot.", fahrenheit=(4, 1, 18, 1), shown_when="hot_outside_fan"),
    Setting("switch_wait", 5, Kind.MINUTES, "advanced", 1, 60, 1, "Wait between heating and cooling", "Protects the AC. Going straight from heating to cooling, or back, can damage its compressor."),
)
# fmt: on
SETTINGS_BY_KEY = {setting.key: setting for setting in SETTINGS}
DEFAULTS = {setting.key: setting.default for setting in SETTINGS}

# Once one setting, the same distance both sides of the target. A saved value
# carries over to the two near sides, where the AC still starts as soon as it did.
OLD_COMFORTABLE_RANGE = "tolerance"
NEAR_SIDES = ("warm_cool_over", "cold_heat_under")
FAR_SIDES = ("warm_heat_under", "cold_cool_over")


def carry_over_comfortable_range(saved: dict[str, Any]) -> dict[str, Any]:
    """Saved settings with the old comfortable range moved to the two near sides."""
    saved = dict(saved)
    if OLD_COMFORTABLE_RANGE in saved:
        value = saved.pop(OLD_COMFORTABLE_RANGE)
        for key in NEAR_SIDES:
            saved.setdefault(key, value)
    return saved


# Common AC fan speed names and the Local Warming fan speed they most likely are.
FAN_NAME_GUESSES = {
    "quiet": "quiet",
    "silent": "quiet",
    "silence": "quiet",
    "low": "low",
    "medium": "medium",
    "mid": "medium",
    "high": "high",
    "turbo": "turbo",
    "powerful": "turbo",
    "strong": "turbo",
}
SIGNAL_STATUS = f"{DOMAIN}_status"  # something the panel shows has changed


def resolve_settings(
    house: dict[str, Any], overrides: dict[str, Any]
) -> dict[str, Any]:
    """A room's settings: its overrides on top of the house defaults."""
    return {
        key: overrides.get(key, house.get(key, default))
        for key, default in DEFAULTS.items()
    }
