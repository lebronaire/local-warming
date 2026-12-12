"""Tests for controller.py."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.local_warming import controller

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
LONG_AGO = T0 - timedelta(hours=2)


def minutes_ago(minutes: float) -> datetime:
    return T0 - timedelta(minutes=minutes)


def make_room(ac: dict | None = None, **changes) -> controller.Room:
    """A room in Auto, cooling, comfortable. The AC's own sensor reads 1 °C warm."""
    base_ac = controller.Ac(
        mode="cool",
        setpoint=23,
        fan_speed="low",
        modes=frozenset({"heat", "cool", "fan_only"}),
        fan_speeds=("low", "medium", "high"),
        step=1,
        min_setpoint=16,
        max_setpoint=30,
        temperature=23,
    )
    base = controller.Room(
        target=22,
        feels_like=22,
        humidity=50,
        mode="auto",
        fan_mode="auto",
        ac=replace(base_ac, **(ac or {})),
        fan_reach=(0.0, 0.2, 0.4),
        last_heating=LONG_AGO,
        last_cooling=LONG_AGO,
    )
    return replace(base, **changes)


def test_off_does_nothing():
    decision = controller.decide(make_room(mode="off", feels_like=30), T0)
    assert decision == controller.Decision()


# --- Setpoint: the AC's own reading, less the gap ---


def test_too_warm_sets_the_acs_reading_less_the_gap():
    room = make_room(feels_like=24, ac={"temperature": 25, "setpoint": 25})
    decision = controller.decide(room, T0)
    assert decision.setpoint == 23
    assert decision.fan_speed == "high"  # far from the target


def test_a_little_too_warm_lowers_the_setpoint_a_step():
    decision = controller.decide(make_room(feels_like=22.6, ac={"setpoint": 25}), T0)
    assert decision.setpoint == 22  # 23 - 0.6 = 22.4, on the AC's 1 °C step
    assert decision.fan_speed == "medium"
    # Cooling is never dropped to fan only: stopping and starting the compressor
    # wears it.
    assert decision.mode is None


def test_a_forced_mode_inside_the_band_leaves_the_setpoint():
    room = make_room(feels_like=22.4, mode="cool", ac={"setpoint": 30})
    decision = controller.decide(room, T0)
    assert decision.setpoint is None


def test_too_warm_never_raises_the_setpoint():
    """A reading that jitters up doesn't send the AC another command."""
    room = make_room(feels_like=24, ac={"temperature": 26, "setpoint": 23})
    assert controller.decide(room, T0).setpoint is None


def test_too_cool_never_lowers_the_setpoint():
    room = make_room(
        feels_like=20,
        ac={"mode": "heat", "temperature": 20, "setpoint": 23, "fan_speed": "high"},
    )
    assert controller.decide(room, T0).setpoint is None


def test_too_cool_while_heating_raises_the_setpoint():
    room = make_room(
        feels_like=20, ac={"mode": "heat", "temperature": 21, "setpoint": 21}
    )
    decision = controller.decide(room, T0)
    assert decision.setpoint == 23


def test_setpoint_stays_within_the_acs_range():
    room = make_room(feels_like=30, ac={"temperature": 20, "setpoint": 18})
    assert controller.decide(room, T0).setpoint == 16


def test_setpoint_at_the_acs_limit_sends_nothing_more():
    room = make_room(feels_like=30, ac={"temperature": 20, "setpoint": 16})
    decision = controller.decide(room, T0)
    assert decision.setpoint is None
    room = make_room(
        feels_like=10, ac={"mode": "heat", "temperature": 25, "setpoint": 30}
    )
    assert controller.decide(room, T0).setpoint is None


def test_setpoint_rounds_to_half_degree_steps():
    room = make_room(
        feels_like=22.7, ac={"step": 0.5, "temperature": 23, "setpoint": 24}
    )
    assert controller.decide(room, T0).setpoint == 22.5


def test_an_ac_with_no_reading_of_its_own_goes_by_the_target():
    room = make_room(feels_like=24, ac={"temperature": None, "setpoint": 24})
    assert controller.decide(room, T0).setpoint == 20


# --- Mode in Auto ---


def test_too_cool_with_the_ac_off_heats():
    room = make_room(
        feels_like=20, ac={"mode": "off", "temperature": 21, "setpoint": 25}
    )
    decision = controller.decide(room, T0)
    assert decision.mode == "heat"
    assert decision.setpoint == 23  # the AC reads 21, the room needs 2 more


def test_a_switch_leaves_a_setpoint_that_is_already_right():
    room = make_room(
        feels_like=20, ac={"mode": "off", "temperature": 21, "setpoint": 23}
    )
    decision = controller.decide(room, T0)
    assert decision.mode == "heat"
    assert decision.setpoint is None


def test_a_little_too_warm_with_the_ac_off_uses_fan_only():
    room = make_room(feels_like=22.8, ac={"mode": "off"})
    decision = controller.decide(room, T0)
    assert decision.mode == "fan_only"
    assert decision.setpoint is None
    assert decision.fan_speed == "high"
    assert decision.fan_only_until == T0 + controller.FAN_ONLY_TIME


# Where the AC's fan reaches people strongly: medium takes 0.63 °C off, high 1.35.
STRONG = (0.0, 0.63, 1.35)


@pytest.mark.parametrize(
    ("feels_like", "on", "sent"),
    [
        (22.6, "high", "medium"),  # high would feel 0.75 too cool
        (22.6, "low", "medium"),  # low moves no air
        (22.6, "medium", None),
        (23.0, "medium", None),
        (23.2, "medium", "high"),  # medium leaves it outside the band
        (23.2, "high", None),
        (23.8, "low", "high"),
    ],
)
def test_fan_only_uses_the_lowest_speed_that_is_enough(feels_like, on, sent):
    room = make_room(
        feels_like=feels_like,
        fan_reach=STRONG,
        ac={"mode": "fan_only", "fan_speed": on},
    )
    decision = controller.decide(room, T0)
    # Whatever the fan makes it feel like, the room is as warm as it was: fan only
    # carries on, and never sets off heating (the house, 2026-12-05).
    assert (decision.mode, decision.setpoint) == (None, None)
    assert decision.fan_speed == sent


def test_fan_only_someone_chose_in_a_room_too_warm_for_it_uses_the_highest():
    room = make_room(
        feels_like=25,
        mode="fan_only",
        fan_reach=STRONG,
        ac={"mode": "fan_only", "fan_speed": "low"},
    )
    assert controller.decide(room, T0).fan_speed == "high"


def test_fan_only_with_a_speed_local_warming_does_not_rank_picks_afresh():
    room = make_room(
        feels_like=22.6, fan_reach=STRONG, ac={"mode": "fan_only", "fan_speed": "auto"}
    )
    assert controller.decide(room, T0).fan_speed == "medium"


def test_too_warm_for_the_fan_cools():
    room = make_room(feels_like=24, ac={"mode": "off", "temperature": 25})
    decision = controller.decide(room, T0)
    assert decision.mode == "cool"


@pytest.mark.parametrize("humidity", [None, 60, 75])
def test_humid_or_unknown_air_cools_instead_of_fan_only(humidity):
    room = make_room(feels_like=22.8, humidity=humidity, ac={"mode": "off"})
    assert controller.decide(room, T0).mode == "cool"


def test_an_ac_without_fan_only_cools():
    room = make_room(
        feels_like=22.8, ac={"mode": "off", "modes": frozenset({"heat", "cool"})}
    )
    assert controller.decide(room, T0).mode == "cool"


def test_fan_only_at_its_highest_and_still_too_warm_cools_at_once():
    """1.2 too warm, and the highest fan speed takes off only 0.4."""
    room = make_room(
        feels_like=23.2,
        ac={"mode": "fan_only", "fan_speed": "high", "temperature": 24, "setpoint": 25},
    )
    decision = controller.decide(room, T0)
    assert decision.mode == "cool"
    assert decision.setpoint == 23


# --- Fan only gets ten minutes ---


def test_fan_only_carries_on_inside_its_ten_minutes():
    room = make_room(
        feels_like=22.8, ac={"mode": "fan_only"}, fan_only_since=minutes_ago(9)
    )
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.fan_only_until == T0 + timedelta(minutes=1)


def test_fan_only_still_too_warm_after_ten_minutes_cools():
    room = make_room(
        feels_like=22.8,
        ac={"mode": "fan_only", "fan_speed": "high", "temperature": 24, "setpoint": 25},
        fan_only_since=minutes_ago(10),
    )
    decision = controller.decide(room, T0)
    assert decision.mode == "cool"
    assert decision.setpoint == 23
    assert decision.fan_only_until is None


def test_fan_only_inside_the_band_has_no_time_limit():
    room = make_room(
        feels_like=22.3,
        ac={"mode": "fan_only", "fan_speed": "high"},
        fan_only_since=minutes_ago(60),
    )
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.fan_only_until is None
    assert decision.fan_speed == "low"  # the lowest speed is enough now


def test_fan_only_someone_chose_has_no_time_limit():
    room = make_room(
        feels_like=22.8,
        mode="fan_only",
        ac={"mode": "fan_only"},
        fan_only_since=minutes_ago(60),
    )
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.fan_only_until is None


def test_a_heat_only_ac_is_never_asked_to_cool():
    room = make_room(feels_like=24, ac={"mode": "off", "modes": frozenset({"heat"})})
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.waiting_for is None


# --- Off once the target is reached ---


@pytest.mark.parametrize("feels_like", [21.6, 22.4])
def test_the_ac_off_and_comfortable_stays_off(feels_like):
    room = make_room(feels_like=feels_like, ac={"mode": "off", "fan_speed": "high"})
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.setpoint, decision.fan_speed) == (None, None, None)


@pytest.mark.parametrize("feels_like", [22, 21.5])
def test_cooling_stops_once_the_target_is_reached(feels_like):
    decision = controller.decide(make_room(feels_like=feels_like), T0)
    assert (decision.mode, decision.setpoint, decision.fan_speed) == ("off", None, None)
    assert decision.waiting_for is None


@pytest.mark.parametrize("feels_like", [22, 22.5])
def test_heating_stops_once_the_target_is_reached(feels_like):
    room = make_room(feels_like=feels_like, ac={"mode": "heat"})
    decision = controller.decide(room, T0)
    assert decision.mode == "off"
    assert decision.waiting_for is None


def test_cooling_and_too_cool_goes_off_and_waits_before_heating():
    """A target turned up while cooling: off now, and the wait shows at once."""
    decision = controller.decide(make_room(feels_like=21), T0)
    assert decision.mode == "off"
    assert decision.waiting_for == "heat"
    assert decision.switch_at == T0 + timedelta(minutes=5)


def test_heating_and_too_warm_goes_off_and_waits_before_cooling():
    room = make_room(feels_like=23, ac={"mode": "heat"})
    decision = controller.decide(room, T0)
    assert decision.mode == "off"
    assert decision.waiting_for == "cool"
    assert decision.switch_at == T0 + timedelta(minutes=5)


def test_heating_and_a_little_too_warm_goes_straight_to_fan_only():
    """Fan only doesn't run the compressor, so it needs no wait and no off first."""
    room = make_room(feels_like=22.8, ac={"mode": "heat"})
    decision = controller.decide(room, T0)
    assert decision.mode == "fan_only"
    assert decision.waiting_for is None


def test_a_heat_only_ac_that_is_too_warm_goes_off():
    room = make_room(feels_like=24, ac={"mode": "heat", "modes": frozenset({"heat"})})
    decision = controller.decide(room, T0)
    assert decision.mode == "off"
    assert decision.waiting_for is None


def test_fan_only_stops_once_the_target_is_reached():
    """In a room with no outdoor source, so no fan for hot days."""
    settings = controller.Settings(fan_when_hot_outside=False)
    room = make_room(ac={"mode": "fan_only"}, settings=settings)
    decision = controller.decide(room, T0)
    assert decision.mode == "off"


def test_short_of_the_target_the_setpoint_goes_past_the_acs_reading():
    """23 - 0.3 rounds to 23, where the AC would stop short. So it rounds on: 22.

    Back inside the band isn't enough to stop: off there, it would soon be out again.
    """
    decision = controller.decide(make_room(feels_like=22.3), T0)
    assert (decision.mode, decision.setpoint) == (None, 22)
    room = make_room(feels_like=21.7, ac={"mode": "heat"})
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.setpoint) == (None, 24)


def test_short_of_the_target_a_setpoint_already_past_is_left():
    decision = controller.decide(make_room(feels_like=22.3, ac={"setpoint": 21}), T0)
    assert decision.setpoint is None


# --- The wait between heating and cooling ---


def test_the_wait_counts_from_when_the_ac_was_last_seen_the_other_way():
    room = make_room(feels_like=21, ac={"mode": "off"}, last_cooling=minutes_ago(3))
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.waiting_for == "heat"
    assert decision.switch_at == T0 + timedelta(minutes=2)


def test_after_the_wait_it_switches():
    room = make_room(
        feels_like=21,
        last_cooling=minutes_ago(5),
        ac={"mode": "off", "temperature": 22, "setpoint": 23},
    )
    decision = controller.decide(room, T0)
    assert decision.mode == "heat"
    assert decision.waiting_for is None
    assert decision.switch_at is None


def test_the_wait_is_a_setting():
    settings = controller.Settings(switch_wait=timedelta(minutes=10))
    room = make_room(
        feels_like=21,
        ac={"mode": "off"},
        last_cooling=minutes_ago(6),
        settings=settings,
    )
    assert controller.decide(room, T0).switch_at == T0 + timedelta(minutes=4)


def test_switch_now_skips_the_wait_once():
    room = make_room(
        feels_like=21,
        ac={"mode": "off"},
        last_cooling=minutes_ago(2),
        switch_now_at=minutes_ago(1),
    )
    assert controller.decide(room, T0).mode == "heat"
    # A skip from before the AC last cooled doesn't count for this wait.
    room = replace(room, switch_now_at=minutes_ago(30))
    assert controller.decide(room, T0).mode is None


def test_an_ac_that_was_heating_a_moment_ago_waits_before_cooling():
    room = make_room(feels_like=24, ac={"mode": "off"}, last_heating=minutes_ago(1))
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.waiting_for == "cool"
    assert decision.switch_at == T0 + timedelta(minutes=4)


def test_fan_only_never_waits():
    room = make_room(feels_like=22.8, ac={"mode": "off"}, last_heating=minutes_ago(1))
    assert controller.decide(room, T0).mode == "fan_only"


def test_comfortable_again_ends_the_wait():
    room = make_room(feels_like=21.8, ac={"mode": "off"}, last_cooling=minutes_ago(3))
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.waiting_for is None


# --- Forced mode ---


def test_a_forced_mode_applies_at_once_with_no_wait():
    room = make_room(feels_like=21, mode="heat", ac={"temperature": 22, "setpoint": 22})
    decision = controller.decide(room, T0)
    assert decision.mode == "heat"
    assert decision.setpoint == 23
    assert decision.waiting_for is None


def test_a_forced_mode_is_kept_when_auto_would_switch():
    room = make_room(feels_like=21, mode="cool", ac={"temperature": 22, "setpoint": 22})
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.setpoint == 23  # eased off, so it stops cooling


def test_forced_fan_only_sends_no_setpoint():
    room = make_room(mode="fan_only")
    decision = controller.decide(room, T0)
    assert decision.mode == "fan_only"
    assert decision.setpoint is None


# --- Fan speed ---


def test_comfortable_uses_the_lowest_speed():
    room = make_room(feels_like=22.3, ac={"fan_speed": "high", "setpoint": 22})
    decision = controller.decide(room, T0)
    assert decision.fan_speed == "low"


def test_humid_cooling_uses_the_lowest_speed():
    decision = controller.decide(
        make_room(feels_like=23, humidity=65, ac={"fan_speed": "medium"}), T0
    )
    assert decision.fan_speed == "low"


def test_humid_heating_uses_a_middle_speed():
    room = make_room(feels_like=21, humidity=65, ac={"mode": "heat"})
    assert controller.decide(room, T0).fan_speed == "medium"


def test_the_fans_own_effect_never_changes_its_speed():
    """On high the room feels cooler. Dropping the fan for that would warm it again,
    and the fan would flip for ever. So the speed goes by still air: 1.7 and 0.7 off."""
    room = make_room(feels_like=23.7, ac={"fan_speed": "high"})
    assert controller.decide(room, T0).fan_speed is None
    room = make_room(feels_like=22.7, ac={"fan_speed": "medium"})
    assert controller.decide(room, T0).fan_speed is None


def test_no_fan_speeds_leaves_the_fan_alone():
    room = make_room(feels_like=24, ac={"fan_speeds": (), "fan_speed": None})
    decision = controller.decide(room, T0)
    assert decision.fan_speed is None


def test_a_held_fan_speed_is_sent_until_the_ac_is_on_it():
    room = make_room(feels_like=23, fan_mode="high")
    decision = controller.decide(room, T0)
    assert decision.fan_speed == "high"
    room = make_room(feels_like=23, fan_mode="high", ac={"fan_speed": "high"})
    assert controller.decide(room, T0).fan_speed is None


# --- Direct changes ---


def test_a_setpoint_that_moved_a_step_is_a_direct_change():
    assert controller.is_direct_change(22, 23, step=1)
    assert not controller.is_direct_change(22, 22.4, step=1)


# --- The same readings always settle ---


# --- The fan when it's hot outside ---


def hot_room(outdoor: float = 30, **changes) -> controller.Room:
    """A comfortable room with the AC off, the target 22, and hot outside."""
    return make_room(
        **{"ac": {"mode": "off"}, "outdoor_temperature": outdoor, **changes}
    )


def test_hot_outside_runs_the_fan_on_its_lowest_speed():
    room = hot_room(outdoor=24, ac={"mode": "off", "fan_speed": "high"})  # 22 + 2
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.fan_speed) == ("fan_only", "low")
    assert decision.setpoint is None
    assert decision.fan_only_until is None  # no time limit inside the band


def test_not_hot_enough_outside_leaves_the_ac_off():
    assert controller.decide(hot_room(outdoor=23.9), T0).mode is None


def test_the_fan_goes_by_how_the_room_feels_not_the_target():
    """The room feels 21.6, inside the band: 23.6 outside is 2 hotter."""
    room = hot_room(outdoor=23.6, feels_like=21.6)
    assert controller.decide(room, T0).mode == "fan_only"


def test_cooling_to_the_target_hands_over_to_the_fan():
    room = hot_room(ac={"mode": "cool"})
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.fan_speed) == ("fan_only", None)  # already low


def test_heating_to_the_target_hands_over_to_the_fan():
    room = hot_room(ac={"mode": "heat"})
    assert controller.decide(room, T0).mode == "fan_only"


def test_cooling_short_of_the_target_carries_on_cooling():
    room = hot_room(feels_like=22.3, ac={"mode": "cool", "setpoint": 22})
    assert controller.decide(room, T0).mode is None


@pytest.mark.parametrize("outdoor", [23.1, 23.9])
def test_the_fan_keeps_going_until_outside_is_1_less_hot(outdoor):
    """Started at 2 hotter, stopped under 1 hotter: outdoor jitter can't cycle it."""
    room = hot_room(outdoor=outdoor, ac={"mode": "fan_only"})
    assert controller.decide(room, T0).mode is None


def test_the_fan_stops_once_outside_is_less_than_1_hotter():
    room = hot_room(outdoor=23, ac={"mode": "fan_only"})
    assert controller.decide(room, T0).mode == "off"


def test_a_room_leaving_the_band_goes_back_to_the_usual_rules():
    too_cool = controller.decide(hot_room(feels_like=21.4), T0)
    assert too_cool.mode == "heat"
    too_warm = hot_room(
        feels_like=22.6, ac={"mode": "fan_only"}, fan_only_since=minutes_ago(30)
    )
    assert controller.decide(too_warm, T0).mode == "cool"


def test_the_fan_when_hot_outside_can_be_turned_off():
    settings = controller.Settings(fan_when_hot_outside=False)
    assert controller.decide(hot_room(settings=settings), T0).mode is None


def test_the_hot_outside_threshold_is_a_setting():
    settings = controller.Settings(hot_outside_by=4)
    assert controller.decide(hot_room(outdoor=25.9, settings=settings), T0).mode is None
    assert controller.decide(hot_room(outdoor=26, settings=settings), T0).mode == (
        "fan_only"
    )


def test_without_an_outdoor_reading_the_ac_stays_off():
    assert controller.decide(hot_room(outdoor=None), T0).mode is None


def test_an_ac_without_fan_only_stays_off():
    room = hot_room(ac={"mode": "off", "modes": frozenset({"heat", "cool"})})
    assert controller.decide(room, T0).mode is None


def test_a_forced_mode_is_left_alone_when_hot_outside():
    room = hot_room(mode="cool", ac={"mode": "cool"})
    assert controller.decide(room, T0).mode is None


def settle(ac: dict, feels_like: float, reach: float, held: str, **weather) -> list:
    """Decide and do as told, over and over, in a room whose readings never change.

    ac is what the AC is doing, and is left as the commands made it.
    """
    seen = {"last_heating": LONG_AGO, "last_cooling": LONG_AGO}
    sent = []
    for _ in range(6):
        if ac["mode"] in controller.OTHER_WAY:
            seen[f"last_{ac['mode']}ing"] = T0
        room = make_room(
            feels_like=feels_like,
            fan_reach=(0.0, reach / 2, reach),
            fan_mode=held,
            ac={**ac, "temperature": feels_like + 1},
            **weather,
            **seen,
        )
        decision = controller.decide(room, T0)
        changes = {
            "mode": decision.mode,
            "setpoint": decision.setpoint,
            "fan_speed": decision.fan_speed,
        }
        changes = {key: value for key, value in changes.items() if value is not None}
        if not changes:
            break
        sent.append(decision)
        ac |= changes
    return sent


SETTLE_CASES = [
    (reach, mode, fan, held, tenths / 10)
    for reach in [0.0, 0.4, 0.8, 1.3, 2.5]
    for mode in ["off", "heat", "cool", "fan_only"]
    for fan in ["low", "medium", "high"]
    for held in ["auto", "high"]
    for tenths in range(190, 251)
]


@pytest.mark.parametrize("outdoor", [None, 23.0, 30.0])
@pytest.mark.parametrize("average", [None, 15.0, 25.0])
def test_with_nothing_changing_the_ac_is_told_once_and_left_alone(outdoor, average):
    """Whatever the room feels like, whatever the weather and whatever the AC is
    doing, Local Warming says what it wants once and then sends nothing. No reading,
    fan speed or mode can make it go round in a circle."""
    for reach, mode, fan, held, feels_like in SETTLE_CASES:
        ac = {"mode": mode, "fan_speed": fan, "setpoint": 23.0}
        sent = settle(
            ac,
            feels_like,
            reach,
            held,
            outdoor_temperature=outdoor,
            running_average=average,
        )
        assert len(sent) <= 1, (reach, mode, fan, held, feels_like, sent)


def cool_week_and_hot_week(feels_like: float) -> tuple[dict, dict]:
    return (
        {"running_average": 15.0, "outdoor_temperature": 10.0},
        {"running_average": 25.0, "outdoor_temperature": 10.0},
    )


def outdoor_reading_around_the_rooms(feels_like: float) -> tuple[dict, dict]:
    """A cool week, and an outdoor reading that jitters around how the room feels."""
    return (
        {"running_average": 15.0, "outdoor_temperature": feels_like - 0.1},
        {"running_average": 15.0, "outdoor_temperature": feels_like + 0.1},
    )


@pytest.mark.parametrize(
    "weathers", [cool_week_and_hot_week, outdoor_reading_around_the_rooms]
)
@pytest.mark.parametrize("warm_first", [False, True])
def test_weather_that_goes_back_and_forth_sends_nothing_more(weathers, warm_first):
    """The weather turning can start the AC. Turning back, and turning again, never
    undoes it: the AC is never told the same thing twice, so weather that sits on the
    line can't turn it on and off, or its fan up and down."""
    for reach, mode, fan, held, feels_like in SETTLE_CASES:
        first, second = weathers(feels_like)[:: -1 if warm_first else 1]
        ac = {"mode": mode, "fan_speed": fan, "setpoint": 23.0}
        sent = [
            decision
            for weather in (first, second, first, second)
            for decision in settle(ac, feels_like, reach, held, **weather)
        ]
        for told in ("mode", "fan_speed", "setpoint"):
            values = [getattr(decision, told) for decision in sent]
            values = [value for value in values if value is not None]
            case = (reach, mode, fan, held, feels_like, told)
            assert len(values) == len(set(values)), (case, sent)


def test_without_an_outdoor_reading_a_running_fan_keeps_going():
    """A reading that drops out mustn't turn the AC off and on."""
    room = hot_room(outdoor=None, ac={"mode": "fan_only"})
    assert controller.decide(room, T0).mode is None


# --- With the weather ---


def warm_weather(**changes) -> controller.Room:
    """A hot week, on a cool evening. The AC is off, the air too humid for fan only."""
    return make_room(
        **{
            "ac": {"mode": "off"},
            "humidity": 70,
            "running_average": 25.0,
            "outdoor_temperature": 18.0,
            **changes,
        }
    )


def cold_weather(**changes) -> controller.Room:
    """A cold week. The AC is off, the air too humid for fan only."""
    return make_room(
        **{
            "ac": {"mode": "off"},
            "humidity": 70,
            "running_average": 10.0,
            "outdoor_temperature": 10.0,
            **changes,
        }
    )


def range_of(room: controller.Room) -> controller.ComfortableRange:
    return controller.comfortable_range(
        room.settings, room.feels_like, room.outdoor_temperature, room.running_average
    )


def what_auto_does(room: controller.Room) -> tuple[str | None, str | None]:
    decision = controller.decide(room, T0)
    return decision.mode, decision.waiting_for


@pytest.mark.parametrize(
    ("feels_like", "mode"),
    [(22.5, None), (22.6, "cool"), (20, None), (19.9, "heat")],
)
def test_warm_weather_cools_soon_and_heats_late(feels_like, mode):
    assert what_auto_does(warm_weather(feels_like=feels_like)) == (mode, None)


@pytest.mark.parametrize(
    ("feels_like", "mode"),
    [(21.5, None), (21.4, "heat"), (24, None), (24.1, "cool")],
)
def test_cold_weather_heats_soon_and_cools_late(feels_like, mode):
    assert what_auto_does(cold_weather(feels_like=feels_like)) == (mode, None)


def test_cooling_that_overshoots_in_warm_weather_is_not_followed_by_heating():
    """The house, on hot days: just cooled, the room read a little under its target
    and heating started. It would have warmed up by itself."""
    room = warm_weather(feels_like=21.4, ac={"mode": "cool"})
    assert what_auto_does(room) == ("off", None)


def test_heating_that_overshoots_in_cold_weather_is_not_followed_by_cooling():
    room = cold_weather(feels_like=22.6, ac={"mode": "heat"})
    assert what_auto_does(room) == ("off", None)


def test_hotter_outside_right_now_is_warm_weather_in_a_cool_week():
    room = cold_weather(feels_like=21, outdoor_temperature=21.1)
    assert what_auto_does(room) == (None, None)
    hot = replace(room, feels_like=22.6, outdoor_temperature=23)
    assert what_auto_does(hot) == ("cool", None)


def test_no_hotter_outside_than_the_room_feels_is_not_warm_weather():
    room = cold_weather(feels_like=21, outdoor_temperature=21)
    assert what_auto_does(room) == ("heat", None)


def test_a_cool_evening_in_a_hot_week_is_still_warm_weather():
    room = warm_weather(feels_like=21, outdoor_temperature=12)
    assert what_auto_does(room) == (None, None)


@pytest.mark.parametrize(
    ("average", "zero_point", "weather"),
    [(20, 20, "warm"), (19.9, 20, "cold"), (21, 22, "cold")],
)
def test_the_running_average_is_warm_from_its_zero_point(average, zero_point, weather):
    settings = controller.Settings(zero_point=zero_point)
    room = make_room(
        running_average=average, outdoor_temperature=10.0, settings=settings
    )
    assert range_of(room).weather == weather


@pytest.mark.parametrize("outdoor", [None, 30])
def test_with_no_running_average_both_sides_are_near(outdoor):
    """A room with no outdoor source, or a house still waiting for its average."""
    room = make_room(
        ac={"mode": "off"}, humidity=70, outdoor_temperature=outdoor, feels_like=22.6
    )
    assert range_of(room) == controller.ComfortableRange(
        weather=None, heat_under=0.5, cool_over=0.5
    )
    assert what_auto_does(room) == ("cool", None)
    assert what_auto_does(replace(room, feels_like=21.4)) == ("heat", None)


@pytest.mark.parametrize("average", [10.0, 25.0])
def test_with_no_outdoor_reading_right_now_both_sides_are_near(average):
    """The house, 2026-12-12: 35 outside, the weather forecast not responding and an
    average left over from a cool week. Nothing says it is cold, so cooling starts
    as soon as ever."""
    room = make_room(
        ac={"mode": "off"}, humidity=70, running_average=average, feels_like=22.6
    )
    assert range_of(room) == controller.ComfortableRange(
        weather=None, heat_under=0.5, cool_over=0.5
    )
    assert what_auto_does(room) == ("cool", None)
    assert what_auto_does(replace(room, feels_like=21.4)) == ("heat", None)


def test_each_of_the_four_start_points_is_a_setting():
    settings = controller.Settings(
        warm_cool_over=1, warm_heat_under=3, cold_cool_over=1.5, cold_heat_under=0.8
    )
    warm = range_of(warm_weather(settings=settings))
    assert (warm.heat_under, warm.cool_over, warm.near) == (3, 1, 1)
    cold = range_of(cold_weather(settings=settings))
    assert (cold.heat_under, cold.cool_over, cold.near) == (0.8, 1.5, 0.8)
    nothing_says = range_of(make_room(settings=settings))
    assert (nothing_says.heat_under, nothing_says.cool_over) == (0.8, 1)


@pytest.mark.parametrize("mode", ["heat", "cool"])
def test_an_ac_that_is_running_stops_at_the_target_whatever_the_weather(mode):
    """The weather only moves the start. Where one kind of weather leaves the AC
    running, so does the other."""
    for tenths in range(190, 251):
        room = make_room(
            feels_like=tenths / 10, ac={"mode": mode}, outdoor_temperature=15.0
        )
        warm = controller.decide(replace(room, running_average=25.0), T0)
        cold = controller.decide(replace(room, running_average=10.0), T0)
        assert (warm.mode is None) == (cold.mode is None), tenths / 10


def test_on_the_far_side_and_not_close_the_ac_works_as_it_does_outside_the_range():
    """Heating that started 2.1 under in warm weather, now 1 under: inside the
    comfortable range, but not close to the target."""
    room = warm_weather(
        feels_like=21,
        ac={"mode": "heat", "temperature": 21, "setpoint": 21, "fan_speed": "low"},
    )
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.setpoint, decision.fan_speed) == (
        None,
        22,
        "medium",
    )


def test_a_forced_mode_on_the_far_side_and_not_close_still_gets_its_setpoint():
    room = warm_weather(feels_like=21, mode="heat", ac={"mode": "heat", "setpoint": 16})
    assert controller.decide(room, T0).setpoint == 24


def test_in_cold_weather_the_fan_is_tried_first_when_it_reaches_the_range():
    """2.3 over, and cooling starts at 2 over: the fan's 0.4 is enough."""
    room = cold_weather(feels_like=24.3, humidity=50)
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.fan_speed) == ("fan_only", "high")
    assert decision.fan_only_until == T0 + controller.FAN_ONLY_TIME
    assert what_auto_does(replace(room, feels_like=24.5)) == ("cool", None)


@pytest.mark.parametrize("weather", [warm_weather, cold_weather])
def test_fan_only_picks_its_speed_by_close_to_the_target_whatever_the_weather(weather):
    """0.6 over. High would feel 0.75 under: not close, so medium."""
    room = weather(
        feels_like=22.6,
        humidity=50,
        fan_reach=STRONG,
        ac={"mode": "fan_only", "fan_speed": "high"},
    )
    assert controller.decide(room, T0).fan_speed == "medium"


# --- The fan on hot days starts only close to the target ---


def test_hot_outside_and_inside_the_range_but_not_close_leaves_the_ac_off():
    room = warm_weather(feels_like=20.5, outdoor_temperature=30)
    assert what_auto_does(room) == (None, None)
    assert what_auto_does(replace(room, feels_like=21.5)) == ("fan_only", None)


def test_the_fan_on_a_hot_day_keeps_going_while_the_room_is_inside_the_range():
    room = warm_weather(
        feels_like=20.5, outdoor_temperature=30, ac={"mode": "fan_only"}
    )
    assert what_auto_does(room) == (None, None)
    assert what_auto_does(replace(room, feels_like=19.9)) == ("heat", None)


def test_cooling_that_stops_far_under_the_target_goes_off_not_to_the_fan():
    """A target turned up while cooling, on a hot day."""
    room = warm_weather(feels_like=20.5, outdoor_temperature=30, ac={"mode": "cool"})
    assert what_auto_does(room) == ("off", None)


# --- The reason ---


@pytest.mark.parametrize(
    ("room", "reason"),
    [
        (make_room(feels_like=23), "cooling"),
        (make_room(feels_like=21, ac={"mode": "heat"}), "heating"),
        (make_room(feels_like=22.8, ac={"mode": "fan_only"}), "fan_first"),
        (make_room(feels_like=22.3, ac={"mode": "fan_only"}), "fan_enough"),
        (hot_room(), "fan_hot_outside"),
        (warm_weather(), "warm_weather"),
        (warm_weather(feels_like=21.4, ac={"mode": "cool"}), "warm_weather"),
        (cold_weather(feels_like=23), "cold_weather"),
        (make_room(ac={"mode": "off"}), "no_weather"),
        (make_room(feels_like=21, ac={"mode": "off"}, last_cooling=T0), "no_weather"),
    ],
)
def test_auto_says_why(room, reason):
    assert controller.decide(room, T0).reason == reason


@pytest.mark.parametrize("mode", ["off", "cool", "heat", "fan_only"])
def test_a_mode_someone_chose_needs_no_reason(mode):
    assert controller.decide(make_room(mode=mode), T0).reason is None
