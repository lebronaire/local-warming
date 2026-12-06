"""What a room feels like. Pure functions, no Home Assistant imports. Temperatures in °C."""

import math

RUNNING_AVERAGE_WEIGHT = 0.8


def next_running_average(previous: float, yesterday_mean: float) -> float:
    """Update the running outdoor average with yesterday's daily mean."""
    return (
        1 - RUNNING_AVERAGE_WEIGHT
    ) * yesterday_mean + RUNNING_AVERAGE_WEIGHT * previous


def outdoor_shift(
    running_average: float, strength: float, zero_point: float, cap: float
) -> float:
    """How much warmer (+) or cooler (−) recent weather makes people comfortable indoors."""
    shift = strength * (running_average - zero_point)
    return max(-cap, min(cap, shift))


def seed_running_average(daily_means: list[float]) -> float:
    """Build a running average from past daily means, oldest first. Needs at least one day."""
    average = daily_means[0]
    for mean in daily_means[1:]:
        average = next_running_average(average, mean)
    return average


STILL_AIR = 0.1  # m/s
# Local Warming's fan speeds, lowest first: room for the most speeds an AC is likely to have.
# Each room maps its AC's own speed names onto these.
FAN_SPEEDS = ("quiet", "low", "medium", "high", "turbo")


def ranked_fan_speeds(mapping: dict[str, str], ac_speeds: list[str]) -> tuple[str, ...]:
    """The AC's mapped fan speeds that it offers, lowest first."""
    offered = [speed for speed in mapping if speed in ac_speeds]
    return tuple(sorted(offered, key=lambda speed: FAN_SPEEDS.index(mapping[speed])))


def air_speed(ranked: tuple[str, ...], current: str | None, top: float) -> float:
    """Assumed air speed at people in the room for the AC's current fan speed."""
    if current not in ranked or len(ranked) < 2:
        return STILL_AIR
    return STILL_AIR + (top - STILL_AIR) * ranked.index(current) / (len(ranked) - 1)


def feels_like(
    t: float, rh: float | None, v: float, clo: float, met: float, shift: float
) -> float:
    """What the room feels like: air temperature adjusted for humidity, air movement and the
    outdoor shift. Without humidity, only the shift applies."""
    if rh is None:
        return t - shift
    reference = standard_effective_temperature(t, 50, 0.1, clo, met)
    return t + standard_effective_temperature(t, rh, v, clo, met) - reference - shift


def _saturation_pressure(t: float) -> float:
    """Saturation vapour pressure of water in torr at t °C."""
    return math.exp(18.6686 - 4030.183 / (t + 235.0))


def standard_effective_temperature(
    t: float, rh: float, v: float, clo: float, met: float
) -> float:
    """Standard Effective Temperature (ASHRAE 55) for a seated person.

    Gagge's two-node model as published in ASHRAE 55, with radiant temperature equal to air
    temperature, sea-level pressure and a 1.8258 m² body. Checked in tests against
    pythermalcomfort (MIT licence), which implements the same model.
    """
    v = max(v, 0.1)
    vapour_pressure = rh * _saturation_pressure(t) / 100

    body_weight = 70.0  # kg
    body_area = 1.8258  # m²
    met_w = 58.2  # W/m² per met
    stefan_boltzmann = 5.6697e-8
    sweat_drive, dilation_drive, constriction_drive = 170.0, 120.0, 0.5
    skin_neutral, core_neutral = 33.7, 36.8
    blood_flow_neutral = 6.3
    lewis_ratio = 2.2

    alpha = 0.1  # skin share of body mass
    body_neutral = alpha * skin_neutral + (1 - alpha) * core_neutral
    t_skin, t_core, blood_flow = skin_neutral, core_neutral, blood_flow_neutral
    e_skin = 0.1 * met
    metabolism = met * met_w
    rm = metabolism

    r_clo = 0.155 * clo
    f_a_cl = 1.0 + 0.15 * clo
    i_cl = 0.45 if clo > 0 else 1.0
    w_max = 0.59 * v**-0.08 if clo > 0 else 0.38 * v**-0.29

    h_c = max(3.0, 8.600001 * v**0.53)
    if met > 0.85:
        h_c = max(h_c, 5.66 * (met - 0.85) ** 0.39)
    h_r = 4.7

    q_res = 0.0023 * metabolism * (44.0 - vapour_pressure)
    c_res = 0.0014 * metabolism * (34.0 - t)

    # One-minute steps; the ASHRAE code runs 59 of them.
    for _ in range(59):
        # Clothing surface temperature, by fixed-point iteration. Radiant = air, so t_op = t.
        t_cl = (t_skin / (f_a_cl * (h_r + h_c)) + r_clo * t) / (
            1 / (f_a_cl * (h_r + h_c)) + r_clo
        )
        for _ in range(150):
            h_r = (
                4.0 * 0.95 * stefan_boltzmann * ((t_cl + t) / 2.0 + 273.15) ** 3.0 * 0.7
            )
            r_a = 1.0 / (f_a_cl * (h_r + h_c))
            t_cl_new = (r_a * t_skin + r_clo * t) / (r_a + r_clo)
            converged = abs(t_cl_new - t_cl) <= 0.01
            t_cl = t_cl_new
            if converged:
                break
        else:
            raise ArithmeticError(
                "SET: clothing temperature did not converge"
            )  # pragma: no cover

        q_sensible = (t_skin - t) / (r_a + r_clo)
        core_to_skin = (t_core - t_skin) * (5.28 + 1.163 * blood_flow)
        s_core = metabolism - core_to_skin - q_res - c_res
        s_skin = core_to_skin - q_sensible - e_skin
        t_skin += s_skin * body_area / (0.97 * alpha * body_weight * 60.0)
        t_core += s_core * body_area / (0.97 * (1 - alpha) * body_weight * 60.0)
        t_body = alpha * t_skin + (1 - alpha) * t_core

        skin_signal = t_skin - skin_neutral
        warm_skin, cold_skin = max(skin_signal, 0.0), max(-skin_signal, 0.0)
        core_signal = t_core - core_neutral
        warm_core, cold_core = max(core_signal, 0.0), max(-core_signal, 0.0)
        warm_body = max(t_body - body_neutral, 0.0)

        blood_flow = (blood_flow_neutral + dilation_drive * warm_core) / (
            1 + constriction_drive * cold_skin
        )
        blood_flow = min(max(blood_flow, 0.5), 90.0)
        sweat = min(sweat_drive * warm_body * math.exp(warm_skin / 10.7), 500.0)
        e_sweat = 0.68 * sweat

        r_ea = 1.0 / (lewis_ratio * f_a_cl * h_c)
        r_ecl = r_clo / (lewis_ratio * i_cl)
        e_max = (_saturation_pressure(t_skin) - vapour_pressure) / (r_ea + r_ecl)
        if e_max == 0:  # pragma: no cover  (exact zero; guards a division)
            e_max = 0.001
        sweat_share = e_sweat / e_max
        wettedness = 0.06 + 0.94 * sweat_share
        e_diffusion = wettedness * e_max - e_sweat
        if wettedness > w_max:
            wettedness = w_max
            sweat_share = w_max / 0.94
            e_sweat = sweat_share * e_max
            e_diffusion = 0.06 * (1.0 - sweat_share) * e_max
        if e_max < 0:
            e_diffusion = e_sweat = 0.0
            wettedness = w_max
        e_skin = e_sweat + e_diffusion

        metabolism = rm + 19.4 * cold_skin * cold_core  # shivering
        alpha = 0.0417737 + 0.7451833 / (blood_flow + 0.585417)

    q_skin = q_sensible + e_skin
    p_skin = _saturation_pressure(t_skin)

    # The standard environment: still air, 50 % humidity, clothing standardised for the activity.
    h_c_s = 3.0
    if met > 0.85:
        h_c_s = max(h_c_s, 5.66 * (met - 0.85) ** 0.39)
    h_t_s = h_c_s + h_r
    r_clo_s = 1.52 / (met + 0.6944) - 0.1835
    r_cl_s = 0.155 * r_clo_s
    f_a_cl_s = 1.0 + 0.25 * r_clo_s
    f_cl_s = 1.0 / (1.0 + 0.155 * f_a_cl_s * h_t_s * r_clo_s)
    i_cl_s = 0.45 * h_c_s / h_t_s * (1 - f_cl_s) / (h_c_s / h_t_s - f_cl_s * 0.45)
    h_d_s = 1.0 / (1.0 / (f_a_cl_s * h_t_s) + r_cl_s)
    h_e_s = 1.0 / (
        1.0 / (lewis_ratio * f_a_cl_s * h_c_s) + r_cl_s / (lewis_ratio * i_cl_s)
    )

    # Solve for the temperature at which the standard environment loses the same heat (secant).
    def heat_balance_error(set_t: float) -> float:
        evaporative = wettedness * h_e_s * (p_skin - 0.5 * _saturation_pressure(set_t))
        return q_skin - h_d_s * (t_skin - set_t) - evaporative

    delta = 0.0001
    set_t = round(t_skin - q_skin / h_d_s, 2)
    for _ in range(150):
        err_1 = heat_balance_error(set_t)
        err_2 = heat_balance_error(set_t + delta)
        new = set_t - delta * err_1 / (err_2 - err_1)
        step, set_t = new - set_t, new
        if abs(step) <= 0.01:
            return set_t
    raise ArithmeticError("SET: did not converge")  # pragma: no cover
