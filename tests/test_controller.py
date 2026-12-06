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


def test_a_little_too_warm_lowers_the_setpoint_a_step():
    decision = controller.decide(make_room(feels_like=22.6, ac={"setpoint": 25}), T0)
    assert decision.setpoint == 22  # 23 - 0.6 = 22.4, on the AC's 1 °C step


def test_a_forced_mode_inside_the_band_leaves_the_setpoint():
    room = make_room(feels_like=22.4, mode="cool", ac={"setpoint": 30})
    decision = controller.decide(room, T0)
    assert decision.setpoint is None


def test_the_same_readings_give_the_same_answer_again():
    """Nothing is nudged: once the AC has the setpoint, a second check sends nothing."""
    room = make_room(feels_like=24, ac={"temperature": 25, "setpoint": 25})
    first = controller.decide(room, T0)
    after = replace(room, ac=replace(room.ac, setpoint=first.setpoint))
    assert controller.decide(after, T0 + timedelta(seconds=5)).setpoint is None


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


def test_fan_only_has_no_setpoint():
    room = make_room(
        feels_like=24, humidity=70, ac={"mode": "fan_only"}, mode="fan_only"
    )
    assert controller.decide(room, T0).setpoint is None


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


# Where the AC's fan reaches people strongly: medium takes 0.63 °C off, high 1.35.
STRONG = (0.0, 0.63, 1.35)


@pytest.mark.parametrize(
    ("feels_like", "on", "sent"),
    [
        (22.6, "high", "medium"),  # high would feel 0.75 too cool
        (22.6, "low", "medium"),  # low moves no air
        (22.6, "medium", None),
        (22.7, "medium", None),  # a reading that moves a little changes nothing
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


def test_fan_only_stays_while_the_fan_can_still_reach_the_target():
    room = make_room(feels_like=22.8, ac={"mode": "fan_only"})
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.fan_speed == "high"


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


def test_fan_only_just_started_says_when_its_time_is_up():
    room = make_room(feels_like=22.8, ac={"mode": "off"})
    decision = controller.decide(room, T0)
    assert decision.mode == "fan_only"
    assert decision.fan_only_until == T0 + controller.FAN_ONLY_TIME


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
        feels_like=22.3, ac={"mode": "fan_only"}, fan_only_since=minutes_ago(60)
    )
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.fan_only_until is None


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


def test_cooling_is_never_dropped_to_fan_only():
    """Only a little too warm, but stopping and starting the compressor wears it."""
    decision = controller.decide(make_room(feels_like=22.8), T0)
    assert decision.mode is None


def test_a_heat_only_ac_is_never_asked_to_cool():
    room = make_room(feels_like=24, ac={"mode": "off", "modes": frozenset({"heat"})})
    decision = controller.decide(room, T0)
    assert decision.mode is None
    assert decision.waiting_for is None


# --- Off once the target is reached ---


@pytest.mark.parametrize("feels_like", [21.6, 22, 22.4])
def test_the_ac_off_and_comfortable_stays_off(feels_like):
    room = make_room(feels_like=feels_like, ac={"mode": "off", "fan_speed": "high"})
    decision = controller.decide(room, T0)
    assert (decision.mode, decision.setpoint, decision.fan_speed) == (None, None, None)


@pytest.mark.parametrize("feels_like", [22, 21.9, 21.5])
def test_cooling_stops_once_the_target_is_reached(feels_like):
    decision = controller.decide(make_room(feels_like=feels_like), T0)
    assert (decision.mode, decision.setpoint, decision.fan_speed) == ("off", None, None)
    assert decision.waiting_for is None


@pytest.mark.parametrize("feels_like", [22, 22.1, 22.5])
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


def test_fan_only_carries_on_until_still_air_would_feel_right():
    """Off, the fan's own cooling goes too, and the room is still 22.3."""
    room = make_room(feels_like=22.3, ac={"mode": "fan_only"})
    assert controller.decide(room, T0).mode is None


def test_cooling_carries_on_inside_the_band_until_the_target():
    """Back inside the band isn't enough: off there, it would soon be out again."""
    room = make_room(feels_like=22.3, ac={"setpoint": 22})
    decision = controller.decide(room, T0)
    assert decision.mode is None


def test_heating_carries_on_inside_the_band_until_the_target():
    room = make_room(feels_like=21.7, ac={"mode": "heat", "setpoint": 24})
    assert controller.decide(room, T0).mode is None


def test_short_of_the_target_the_setpoint_goes_past_the_acs_reading():
    """23 - 0.3 rounds to 23, where the AC would stop short. So it rounds on: 22."""
    decision = controller.decide(make_room(feels_like=22.3), T0)
    assert decision.setpoint == 22
    room = make_room(feels_like=21.7, ac={"mode": "heat"})
    assert controller.decide(room, T0).setpoint == 24


def test_short_of_the_target_a_setpoint_already_past_is_left():
    decision = controller.decide(make_room(feels_like=22.3, ac={"setpoint": 21}), T0)
    assert decision.setpoint is None


def test_a_forced_mode_carries_on_at_the_target():
    decision = controller.decide(make_room(mode="cool"), T0)
    assert decision.mode is None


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


def test_far_from_the_target_uses_the_highest_speed():
    decision = controller.decide(make_room(feels_like=24), T0)
    assert decision.fan_speed == "high"


def test_comfortable_uses_the_lowest_speed():
    room = make_room(feels_like=22.3, ac={"fan_speed": "high", "setpoint": 22})
    decision = controller.decide(room, T0)
    assert decision.fan_speed == "low"


def test_a_little_off_uses_a_middle_speed():
    decision = controller.decide(make_room(feels_like=23), T0)
    assert decision.fan_speed == "medium"


def test_humid_cooling_uses_the_lowest_speed():
    decision = controller.decide(
        make_room(feels_like=23, humidity=65, ac={"fan_speed": "medium"}), T0
    )
    assert decision.fan_speed == "low"


def test_humid_heating_uses_a_middle_speed():
    room = make_room(feels_like=21, humidity=65, ac={"mode": "heat"})
    assert controller.decide(room, T0).fan_speed == "medium"


def test_a_fan_already_on_the_right_speed_is_left():
    decision = controller.decide(make_room(), T0)
    assert decision.fan_speed is None


def test_the_fans_own_effect_never_changes_its_speed():
    """On high the room feels cooler. Dropping the fan for that would warm it again,
    and the fan would flip for ever. So the speed goes by still air: 1.7 and 0.7 off."""
    room = make_room(feels_like=23.7, ac={"fan_speed": "high"})
    assert controller.decide(room, T0).fan_speed is None
    room = make_room(feels_like=22.7, ac={"fan_speed": "medium"})
    assert controller.decide(room, T0).fan_speed is None


def test_fan_only_drops_the_fan_once_the_lowest_speed_is_enough():
    room = make_room(feels_like=22.3, ac={"mode": "fan_only", "fan_speed": "high"})
    assert controller.decide(room, T0).fan_speed == "low"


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


def commands_until_settled(
    feels_like: float,
    reach: float,
    mode: str,
    fan: str,
    held: str,
    outdoor: float | None = None,
) -> list[controller.Decision]:
    """Decide and do as told, over and over, in a room whose readings never change."""
    ac = {"mode": mode, "fan_speed": fan, "setpoint": 23.0}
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
            outdoor_temperature=outdoor,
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


@pytest.mark.parametrize("reach", [0.0, 0.4, 0.8, 1.3, 2.5])
@pytest.mark.parametrize("mode", ["off", "heat", "cool", "fan_only"])
@pytest.mark.parametrize("fan", ["low", "medium", "high"])
@pytest.mark.parametrize("held", ["auto", "high"])
@pytest.mark.parametrize("outdoor", [None, 23.0, 30.0])
def test_with_nothing_changing_the_ac_is_told_once_and_left_alone(
    reach, mode, fan, held, outdoor
):
    """Whatever the room feels like and whatever the AC is doing, Local Warming says
    what it wants once and then sends nothing. No reading, fan speed or mode can
    make it go round in a circle."""
    for tenths in range(190, 251):
        sent = commands_until_settled(tenths / 10, reach, mode, fan, held, outdoor)
        assert len(sent) <= 1, (tenths / 10, sent)


def test_without_an_outdoor_reading_a_running_fan_keeps_going():
    """A reading that drops out mustn't turn the AC off and on."""
    room = hot_room(outdoor=None, ac={"mode": "fan_only"})
    assert controller.decide(room, T0).mode is None
