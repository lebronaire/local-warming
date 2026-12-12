"""Plain words for the panel and the logbook."""

import pytest

from custom_components.local_warming import words


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ("resume", "resumed"),
        ("away", "AC off because everyone's away"),
        ("home", "back to Auto because someone's home"),
        ("no_reading", "AC off because no temperature sensor is sending readings"),
        ("switch_now", "switched now, without the wait that protects the AC"),
        ("control_off", "Local Warming turned off, so the AC works like a normal AC"),
        ("control_on", "Local Warming turned back on"),
        ("safety_stop", "stopped, because the AC was being changed too often"),
    ],
)
def test_a_change_in_plain_words(change, said):
    assert words.describe_change({"change": change, "direct": False}) == said


def test_a_mode_without_a_name_reads_as_words():
    assert words.mode_name("heat_cool") == "Heat cool"


BOTH = {"cool": "22.5°", "heat": "20°"}
NEAR = {"cool": "22.5°", "heat": "21.5°"}
OVER = {"cool": "24°", "heat": "21.5°"}


@pytest.mark.parametrize(
    ("code", "starts", "line"),
    [
        ("cooling", BOTH, "Cooling until it feels like 22°."),
        ("heating", BOTH, "Heating until it feels like 22°."),
        ("fan_first", BOTH, "Fan first. Cooling starts if that isn't enough."),
        ("fan_enough", BOTH, "The fan is enough for now."),
        ("fan_hot_outside", BOTH, "Fan on. It's hotter outside."),
        ("idle", NEAR, "Cooling starts at 22.5°, heating at 21.5°."),
        ("idle", {"heat": "21.5°"}, "Heating starts at 21.5°."),
        ("cooling_down", OVER, "Cooling down by itself. Cooling starts at 24°."),
        ("just_heated", OVER, "Just heated. Cooling starts at 24°."),
        ("warming_up", BOTH, "Warming up by itself. Heating starts at 20°."),
        ("just_cooled", BOTH, "Just cooled. Heating starts at 20°."),
        # An AC that can't heat: the far side is one it never starts on.
        ("just_cooled", {"cool": "22.5°"}, "Cooling starts at 22.5°."),
        ("idle", {}, None),  # an AC with only a fan
    ],
)
def test_why_the_ac_is_doing_what_it_is(code, starts, line):
    assert words.reason(code, "22°", starts) == line


def test_every_reason_the_controller_gives_has_words():
    assert set(words.REASON_STATES) == set(words.REASONS) | set(words.RESTING)
