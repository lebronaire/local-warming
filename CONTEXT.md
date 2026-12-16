# Local Warming

Controls AC units so each room holds what it should feel like, not an air temperature.

## Comfort

**Feels-like**:
A room's estimated felt temperature, built from air temperature, humidity, air movement and the outdoor shift. Equals air temperature at 50% humidity, still air, no shift. The number people see leaves the fan's air movement out (worked out on the lowest fan speed), and control goes by that same number.
_Avoid_: SET (that's the formula), apparent temperature, heat index

**Outdoor shift**:
The amount subtracted from feels-like to account for recent outdoor weather (dressing for it, acclimatising). Shown to people as Outdoor adjustment.
_Avoid_: outdoor offset, adaptive offset

**Running average**:
The weighted mean of recent daily outdoor temperatures that drives the outdoor shift.

## Control

**Target**:
What a room should feel like. The one number family members see and set.
_Avoid_: setpoint, set temperature

**Setpoint**:
The temperature Local Warming sends to the AC to deliver the target.
_Avoid_: target

**Comfortable range**:
The range around the target in which Auto leaves the AC off. The AC starts when feels-like leaves it and stops at the target. Each side is at the near side, or at the far side in the hour after a run the other way, or while the room is past the near side on it and heading back.
Shown as the green band on the card. Two settings: how far off the target the AC starts, and how far while the room is getting there by itself.
_Avoid_: tolerance, the band, deadband, hysteresis

**Heading back**:
A room left alone is moving toward its target: feels-like is at least 0.1 °C closer to the target than 30 minutes ago, by readings since the AC last heated or cooled. Worked out afresh at every check. Uses no outdoor source.
_Avoid_: trend (fine in docs for the idea, not for the state), drifting, warm weather, cold weather

**The hour after a run**:
The hour after the AC heats or cools, in which the other one of the two starts only at the far side, so the AC never answers its own overshoot.
_Avoid_: cooldown, lockout

**Near side**, **far side**:
The two distances from the target at which Auto starts the AC: the near side (0.5 °C) normally, the far side (2 °C) while the room is heading back or in the hour after a run the other way.

**Close to the target**:
No further from the target, either way, than the near side reaches, whatever the comfortable range is doing.

**Reason**:
The line on a room's card that says why the AC is doing what it is doing, in a room Local Warming runs in Auto.
_Avoid_: explanation, hint, tooltip

**Fan on hot days**:
In Auto, the AC on fan only at its lowest speed in a room close to its target, because it is hotter outside than the room feels. A setting, with how much hotter as a second setting.

**Forced mode**:
Heat, Cool or Fan only, picked by a person, which Local Warming keeps instead of choosing the mode itself.

**Held fan speed**:
A fan speed a person picked, which Local Warming keeps until fan mode Auto or a target change.

**Manual**:
A room whose mode or fan speed a person chose: a forced mode, a held fan speed or the room switched off.
_Avoid_: held by someone, in charge, override

**Resume**:
A person returning a room to Local Warming: mode and fan back to Auto, target unchanged, everything worked out again. Picking Auto as the room's mode is Resume.
_Avoid_: hand back, take control, reset

**Check**:
One pass of reading everything and putting the AC right: a snapshot, then decide and act. Runs when something changes or is due.
_Avoid_: tick, poll, evaluate, update

**Snapshot**:
Everything a room cares about, read at one moment: its sensors, the AC, its people, the values worked out from them and the facts Local Warming keeps.
_Avoid_: cache, internal state

**Wait between heating and cooling**:
The few minutes Auto waits before taking the AC from heating to cooling, or back, to protect its compressor. The only wait in AC control.
_Avoid_: rate limit, changeover delay, cooldown, lockout

**Switch now**:
A person skipping the wait between heating and cooling, once, from the room card or the room's Switch now button.
_Avoid_: override, force

**Safety stop**:
Local Warming stopping itself in one room because it sent that room's AC too many commands in a few minutes. The AC is turned off and sent nothing more until a person chooses Start again. The room's status is Stopped.
_Avoid_: lockout, fault, error, rate limit

**Start again**:
A person ending a safety stop: the button on a stopped room's card (the room's Resume button), choosing a mode, or turning Local Warming off and on for the room.

**Settling time**:
The 30 seconds after Local Warming sends a command, in which a difference on the AC is its reply, not a direct change. Fixed, and holds nothing back.
_Avoid_: grace period, debounce

**Status**:
What a room's AC is doing, in a word: Cooling, Heating, Fan only, Cooling soon, Heating soon, Idle (Auto, AC resting), Manual, Away, Off, No reading (no temperature reading for 10 minutes, so the AC is off), Offline (the AC isn't responding), Stopped (a safety stop) or Disabled (Normal AC). Never whether the room feels right.
_Avoid_: Comfortable, state

**Away**:
A room whose people are all away, so Local Warming has turned its AC off. Still in Auto; back on when one of them gets home. A change on the thermostat while they're away ends it; a change seen on the AC doesn't. Worked out afresh at every check, never remembered.
_Avoid_: vacation, eco, setback

**Room's people**:
The people a room follows for Away: the house's, unless the room picks its own.

**Local Warming fan speed**:
One of five fan speeds, quiet to turbo, that each AC fan speed is matched to. Sets the order Local Warming uses the AC's speeds in.
_Avoid_: fan level, fan step

**Fan speed mapping**:
A room's match of each Local Warming fan speed to one of its AC's fan speeds, or to none.

**Weather forecast**:
A weather integration's current conditions, used as the outdoor temperature and humidity where there is no outdoor sensor.
_Avoid_: weather station (that's a sensor)

## Changes

**Target change**:
Any change to a room's target, mode or fan speed that Local Warming didn't make itself, by a person or an automation.
_Avoid_: user change, override

**History**:
The chart at the top of a room's page in the panel: room temperature, feels-like, target and outdoor temperature over time, with a band wherever the AC was cooling, heating or on fan only. Read from Home Assistant's own history. Admins only.
_Avoid_: graph, trend chart; not the same as Events

**Where it's heading**:
The dotted line on a room's History from now to an hour ahead: the room's recent feels-like trend carried on, with a mark where Auto would start the AC. Where the room goes left alone, not a promise. The code calls it the room's forecast.
_Avoid_: prediction

**Events**:
A room's history as the panel shows it: every target change and Local Warming's own (Away, a safety stop), with who made it. Admins only.
_Avoid_: log, changes

**Normal AC**:
A room with its Local Warming switch off. The thermostat sets the AC directly and Local Warming leaves the AC alone.
_Avoid_: bypass, manual mode, paused

**Direct change**:
A target change made on the AC itself (remote, wall panel, the AC's entity) rather than on Local Warming's thermostat. The number set on the AC becomes the target.
_Avoid_: override, AC override

**Target limits**:
The lowest and highest target the thermostat, voice and direct changes accept, and the lowest and highest setpoint Local Warming sends the AC. Shown as Temperature range.

## Setup

**House**:
Everything Local Warming controls in one Home Assistant install, with its outdoor sensors and house defaults.
_Avoid_: home, site

**Room**:
One space with one AC, its own room sensors and its own target.
_Avoid_: zone, area

**House default**:
A setting's value for every room without a room override.

**Room override**:
A setting's value for one room, replacing the house default. Used only for settings.

**Thermostat**:
A room's Local Warming `climate` entity, the one with the fire icon. Its target is the room's target and its current temperature is feels-like. Not the AC's own entity.

**Panel**:
The admin-only Local Warming page in Home Assistant's sidebar: every room's card, History, Events and all settings.
_Avoid_: dashboard, config flow, options

**Room card**:
Local Warming's own dashboard card for one room: status (what the AC is doing), feels-like, target, comfortable range, the reason, the room's mode and fan speed to pick from, and Switch now. The panel shows the same card for each room.
_Avoid_: widget, tile, custom card
