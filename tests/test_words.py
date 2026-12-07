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
