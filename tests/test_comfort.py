"""Tests for comfort.py. Expected values come from published figures or hand-worked examples."""

import itertools

import pytest
from pythermalcomfort.models import set_tmp

from custom_components.local_warming import comfort


def test_running_average_weights_yesterday_by_one_fifth():
    # 0.2 × 30 + 0.8 × 20 = 22
    assert comfort.next_running_average(
        previous=20, yesterday_mean=30
    ) == pytest.approx(22)


def test_seeding_starts_at_oldest_day_and_rolls_forward():
    # start 10; then 0.2 × 20 + 0.8 × 10 = 12; then 0.2 × 30 + 0.8 × 12 = 15.6
    assert comfort.seed_running_average([10, 20, 30]) == pytest.approx(15.6)


# Strength 0.15, zero point 20, cap 2.
@pytest.mark.parametrize(
    ("running_average", "expected"),
    [
        (0, -2),
        (6.7, -1.995),
        (10, -1.5),
        (15, -0.75),
        (20, 0),
        (25, 0.75),
        (30, 1.5),
        (40, 2),
    ],
)
def test_outdoor_shift_follows_design_table(running_average, expected):
    shift = comfort.outdoor_shift(running_average, strength=0.15, zero_point=20, cap=2)
    assert shift == pytest.approx(expected)


# SET checked against pythermalcomfort 3.3.0, seated, radiant temperature = air temperature.
SET_CASES = list(
    itertools.product(
        [16, 20, 22, 25, 28, 32],  # air temperature
        [20, 50, 80],  # humidity
        [0.1, 0.2, 0.3],  # air speed
        [
            (0.7, 1.1),
            (0.5, 1.0),
            (1.0, 1.2),
            (0.9, 0.8),
        ],  # (clothing, activity); 0.8 ≈ sleeping
    )
) + [
    (38, 90, 0.1, (0.7, 1.1)),  # hot, humid room with the AC off: sweat can't evaporate
]


@pytest.mark.parametrize(("t", "rh", "v", "clo_met"), SET_CASES)
def test_set_matches_reference_library(t, rh, v, clo_met):
    clo, met = clo_met
    expected = set_tmp(
        tdb=t,
        tr=t,
        v=v,
        rh=rh,
        met=met,
        clo=clo,
        position="sitting",
        limit_inputs=False,
        round_output=False,
    ).set
    assert comfort.standard_effective_temperature(t, rh, v, clo, met) == pytest.approx(
        float(expected), abs=0.01
    )


DEFAULTS = {"clo": 0.7, "met": 1.1}


@pytest.mark.parametrize("t", [18, 22, 26, 30])
def test_feels_like_equals_air_temperature_at_reference_conditions(t):
    # At 50 % humidity in still air with no shift, feels-like is air temperature.
    assert comfort.feels_like(t, rh=50, v=0.1, shift=0, **DEFAULTS) == pytest.approx(
        t, abs=0.01
    )


def test_feels_like_subtracts_outdoor_shift():
    assert comfort.feels_like(22, rh=50, v=0.1, shift=1.5, **DEFAULTS) == pytest.approx(
        20.5, abs=0.01
    )


def test_feels_like_without_humidity_is_air_temperature_minus_shift():
    # No humidity or air movement effect without a humidity sensor.
    assert comfort.feels_like(
        25, rh=None, v=0.3, shift=0.75, **DEFAULTS
    ) == pytest.approx(24.25)


# Going from 40 % to 70 % humidity raises feels-like by these amounts.
@pytest.mark.parametrize(("t", "rise"), [(22, 0.4), (25, 1.1), (27, 1.7), (30, 2.7)])
def test_humidity_effect_matches_design_figures(t, rise):
    dry = comfort.feels_like(t, rh=40, v=0.1, shift=0, **DEFAULTS)
    humid = comfort.feels_like(t, rh=70, v=0.1, shift=0, **DEFAULTS)
    assert humid - dry == pytest.approx(rise, abs=0.1)


# 0.2 m/s lowers feels-like by about 0.4 °C, 0.3 m/s by about 1.2 °C, 20 to 30 °C.
@pytest.mark.parametrize("t", [20, 25, 30])
@pytest.mark.parametrize(("v", "drop"), [(0.2, 0.4), (0.3, 1.2)])
def test_air_movement_effect_matches_design_figures(t, v, drop):
    still = comfort.feels_like(t, rh=50, v=0.1, shift=0, **DEFAULTS)
    moving = comfort.feels_like(t, rh=50, v=v, shift=0, **DEFAULTS)
    assert still - moving == pytest.approx(drop, abs=0.2)


# Lowest speed 0.1 m/s, highest the top value, evenly spread between.
@pytest.mark.parametrize(
    ("current", "expected"), [("low", 0.1), ("medium", 0.15), ("high", 0.2)]
)
def test_air_speed_spreads_ranked_speeds_evenly(current, expected):
    ranked = ("low", "medium", "high")
    assert comfort.air_speed(ranked, current, top=0.2) == pytest.approx(expected)


@pytest.mark.parametrize("current", ["auto", "breeze", None])
def test_auto_and_unused_speeds_count_as_still_air(current):
    assert comfort.air_speed(("low", "high"), current, top=0.3) == pytest.approx(0.1)


def test_a_single_speed_counts_as_still_air():
    assert comfort.air_speed(("low",), "low", top=0.3) == pytest.approx(0.1)


def test_fan_speeds_rank_by_their_local_warming_speed_not_their_name():
    mapping = {"3": "high", "1": "low", "middle": "medium", "boost": "turbo"}
    assert comfort.ranked_fan_speeds(
        mapping, ["auto", "boost", "1", "middle", "3"]
    ) == (
        "1",
        "middle",
        "3",
        "boost",
    )


def test_ranked_fan_speeds_leave_out_speeds_the_ac_does_not_offer():
    mapping = {"low": "low", "high": "high"}
    assert comfort.ranked_fan_speeds(mapping, ["auto", "high"]) == ("high",)


def test_local_warming_has_five_fan_speeds_lowest_first():
    assert comfort.FAN_SPEEDS == ("quiet", "low", "medium", "high", "turbo")
