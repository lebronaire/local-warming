# Local Warming

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/lebronaire/local-warming/main/custom_components/local_warming/brand/dark_logo@2x.png">
    <img alt="Local Warming" width="420" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/custom_components/local_warming/brand/logo@2x.png">
  </picture>
</p>

<p align="center"><em>Think globally, cool locally.</em></p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img alt="HACS custom repository" src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge"></a>
  <a href="https://github.com/lebronaire/local-warming/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/lebronaire/local-warming?include_prereleases&style=for-the-badge"></a>
  <a href="https://github.com/lebronaire/local-warming/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/lebronaire/local-warming/ci.yml?branch=main&label=tests&style=for-the-badge"></a>
  <img alt="Test coverage: 100%" src="https://img.shields.io/badge/coverage-100%25-brightgreen?style=for-the-badge">
  <a href="LICENSE"><img alt="Licence" src="https://img.shields.io/github/license/lebronaire/local-warming?style=for-the-badge"></a>
</p>

<p align="center">
  <img alt="The Rooms tab of the Local Warming panel with four rooms: one cooling, one on fan only and two Away because everyone is out." width="720" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/panel-rooms.png">
</p>

Your AC holds the air at a number. Whether that number is comfortable depends on the day: 22 is sticky when it's humid and a bit fresh after a hot week. So someone picks up the remote. Then someone else does.

Local Warming is a Home Assistant integration that holds what a room *feels like* instead. Each room gets one number, and Local Warming works the AC to keep the room feeling like it, through humid afternoons and cold snaps alike.

It's free and runs entirely on your own Home Assistant. The family doesn't have to learn anything new.

<p align="center">
  <img alt="One target of 22 on three different days. After a cold, dry week the air is held at 20.7 °C. In a mild week it is held at 22 °C. After a hot, sticky week it is held at 23.1 °C. All three feel like 22." width="780" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/feels-like.svg">
</p>

## Why you might like it

- **One number that means comfortable.** Set 22 and the room feels like 22, on a dry winter night and on a muggy summer afternoon.
- **Nothing for the family to learn.** They use the thermostat card or the voice assistant they already use, kids included. Any thermostat card works.
- **The remote still wins.** Press 20 on the remote and the room's target becomes 20. Local Warming never changes a person's choice back.
- **A calmer AC.** It rests while the room is comfortable and goes off when everyone is out. It gets few commands, which means fewer beeps and less stopping and starting for the compressor.
- **Nothing leaves the house.** No cloud service and no account.

## How it knows what a room feels like

Four things go into the feels-like number.

| What | Where it comes from |
|---|---|
| Room temperature | The sensors you pick for the room. Pick several and Local Warming averages them |
| Humidity | Humidity sensors in the room (optional) |
| Air movement | The AC's fan speed |
| Recent weather | The last several days outside, from a weather forecast or an outdoor sensor (optional) |

At 50% humidity, in still air, with a recent outdoor average of 20 °C, a room that feels like 22 has an air temperature of 22 °C. So the number behaves like the thermostat setting everyone already knows. Away from those conditions it moves:

- **Humidity.** At 25 °C, going from 40% to 70% humidity feels 1.1 °C warmer.
- **Weather.** People dress for the week and get used to it. After days averaging 30 °C outside, a target of 22 holds the room's air at 23.5 °C, and it feels the same.

The sums behind it are Standard Effective Temperature from ASHRAE 55, the comfort standard used for buildings. You can forget that straight away. Everyone else in the house will only ever see "Feels like 22".

## What you need

- Home Assistant 2026.11 or newer.
- [HACS](https://hacs.xyz/), for the install below.
- Each AC already in Home Assistant as a thermostat (a `climate` entity). One AC per room.
- At least one temperature sensor for each room. The AC's own temperature reading works.

**More than one sensor is fine.** Give a room two or three temperature sensors and Local Warming averages them. If one drops out or runs flat, it carries on with the rest. Humidity sensors work the same way.

Optional, and worth having:

- **A humidity sensor in each room.** Without one, humidity and air movement are left out of feels-like, and Auto never uses fan only.
- **A weather forecast or an outdoor temperature sensor.** Without one, there is no adjustment for the weather. Any weather integration works.
- **People** set up in Home Assistant, so rooms can turn off when everyone is out.

## Install

[![Open your Home Assistant instance and open Local Warming inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lebronaire&repository=local-warming&category=integration)

1. Press the button above. Or open HACS, choose **Custom repositories** from the menu at the top right, and add `https://github.com/lebronaire/local-warming` as an **Integration**.
2. Find **Local Warming** in HACS and choose **Download**.
3. Restart Home Assistant.

<details>
<summary>Without HACS</summary>

1. Download the latest [release](https://github.com/lebronaire/local-warming/releases).
2. Copy the `custom_components/local_warming` folder into the `custom_components` folder of your Home Assistant configuration.
3. Restart Home Assistant.

</details>

## Set up

[![Open your Home Assistant instance and start setting up Local Warming.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=local_warming)

1. Go to **Settings → Devices & services → Add integration** and pick **Local Warming**. It asks no questions.
2. Open **Local Warming** in the sidebar. Only admins see it. This panel holds every room and every setting.
3. Choose **Add a room** and give it:
   - a name
   - its AC
   - one or more temperature sensors, best away from the AC and the sun
   - one or more humidity sensors, if the room has any
4. Match the fan speeds. AC brands name them differently, so the room lists Local Warming's five speeds (Quiet, Low, Medium, High, Turbo) and asks which of the AC's speeds goes with each. Common names are filled in for you.
5. Save. Local Warming starts looking after the room straight away.

<p align="center">
  <img alt="Adding a room in the Local Warming panel: its name, its AC, its temperature and humidity sensors, and its fan speeds." width="520" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/add-room.png">
</p>

6. Open the **Settings** tab for the house and pick:
   - **Weather:** a weather forecast or an outdoor sensor. A forecast works; a sensor is more accurate.
   - **People:** who the rooms follow for turning off when everyone is out. A room can pick its own people instead.
   - **Your AC:** the lowest and highest temperature the AC takes. Home Assistant often shows a wider range than the AC really accepts, so check on the AC itself.

Repeat steps 3 to 5 for each room. Every room follows the house's settings until you change one for that room.

## Everyday use

Each room gets a thermostat with a fire icon. That is what the family uses, on any thermostat card or by voice. Its temperature is what the room feels like, and the number they set is what it should feel like.

| Mode | What happens |
|---|---|
| Auto | Local Warming chooses heating, cooling or fan only, and rests the AC while the room is comfortable. It works with the weather (below). |
| Heat, Cool, Fan only | The AC stays in that mode. Local Warming still sets the AC's temperature and fan speed to reach the target. |
| Off | The AC is off and stays off. |

- **Voice.** "Set the lounge room to 22" sets what the room should feel like.
- **The remote still works.** A number set on the AC becomes the room's target. A mode or fan speed picked there is kept too.
- **Manual.** When someone picks a mode or a fan speed, the room shows Manual and Local Warming keeps their choice. Picking Auto gives the room back to Local Warming, with the target where they left it.
- **Away.** Once everyone a room follows has been out for 5 minutes, its AC goes off. Until then the room card counts down ("Away in 4:32"), so the wait is plain to see. It comes back in Auto when one of them gets home. Turn a room on from your phone while everyone is out and it stays on. With nobody home to press the remote, a change on the AC itself doesn't count, and the AC goes off again.
- **Auto works with the weather.** An AC's own Auto holds one temperature from both sides, so a room just cooled on a hot day can end up being heated. Local Warming looks at the weather first. In warm weather it cools as soon as a room is 0.5 °C over its target, and heats only once it is 2 °C under: a room a little cool warms up by itself. In cold weather it is the other way round. Warm weather means it is hotter outside right now than the room feels, or the recent outdoor average is 20 °C or more. All four distances are settings. A house with no weather forecast or outdoor sensor starts either way at 0.5 °C, and so does any house while its outdoor source isn't giving a reading.
- **It says why.** In Auto the room card has a line under the bar: "Cooling until it feels like 22°.", or for a resting AC, "Warm weather. Cooling starts at 22.5°, heating at 20°." The Status sensor has the same line as its `reason` attribute.
- **Heating soon, Cooling soon.** Going straight from heating to cooling can damage an AC, so Auto waits 5 minutes first. The room card counts down and says why. **Switch now** skips the wait once.
- **Fan on hot days.** When it is at least 2 °C hotter outside than the room feels, a comfortable room keeps the AC's fan on its lowest speed. It needs an AC with a fan only mode and a weather forecast or outdoor sensor.
- **Normal AC.** Each room has a Local Warming switch. Turn it off and the thermostat sets the AC directly, like any other. Turn it on again and the room goes back to Auto with its earlier target.

Curious why a room feels the way it does? Each room's page in the panel breaks it down: air, humidity, fan and the weather lately. It also lists every change and who made it, which settles a surprising number of arguments.

<p align="center">
  <img alt="A room's page in the Local Warming panel. The room is idle and feels like 20.4. Four tiles show why: air 20.5, humidity 45%, fan Low, and outside lately 20.5, which makes it feel 0.1 cooler." width="440" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/room-page.png">
</p>

## Use your own cards

**You don't need Local Warming's card.** A room's thermostat is a standard Home Assistant `climate` entity, so every card that works with a thermostat works with Local Warming. Keep the dashboard you already like.

Point the card at the room's Local Warming thermostat, the one with the fire icon, and leave the AC's own entity off the dashboard.

Home Assistant's own thermostat card:

```yaml
type: thermostat
entity: climate.lounge_room_local_warming
```

[Bubble Card](https://github.com/Clooos/bubble-card):

```yaml
type: custom:bubble-card
card_type: climate
entity: climate.lounge_room_local_warming
```

[Mushroom](https://github.com/piitaya/lovelace-mushroom):

```yaml
type: custom:mushroom-climate-card
entity: climate.lounge_room_local_warming
```

On any of them, the current temperature is what the room feels like and the target is what it should feel like. Modes and fan speeds work as they always do.

Each room also has sensors and buttons, so your own cards can show everything the room card does. Add the room's **Status** sensor to show what the AC is doing, **Feels like** for the number on its own, and the **Switch now** button for the wait between heating and cooling. The full list is under [What each room gets](#what-each-room-gets).

<p align="center">
  <img alt="A Bubble Card climate card showing a room that is cooling, with its target of 21 °C." width="500" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/own-cards.png">
</p>

## The room card

Local Warming's own card shows one room at a glance: what the AC is doing, what the room feels like, the target with − and +, the comfortable range as a green band, and a line saying why the AC is doing what it is. Tap the mode or the fan speed to change it. The card takes its colour from what the AC is doing, so a dashboard of rooms reads from across the kitchen.

<p align="center">
  <img alt="The Local Warming room card for a room that is cooling: it feels like 21.7 at 70% humidity, the target is 21, a green band shows the comfortable range, and a line under it says it is cooling until it feels like 21." width="420" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/room-card.png">
</p>

Edit a dashboard, add a card and search for **Local Warming room**. Pick the room.

In YAML:

```yaml
type: custom:local-warming-room-card
entity: climate.lounge_room_local_warming
```

`entity` is the room's Local Warming thermostat. It is the only setting. The card doesn't show the room's name, so put it under a heading.

## Make the room card yours

The card takes its colours from your Home Assistant theme, and every colour and size can be changed without touching its file. Theme variables, class names for card-mod and CSS parts are all listed in [ROOM-CARD.md](ROOM-CARD.md).

## What each room gets

| Entity | Shows |
|---|---|
| Thermostat (fire icon) | Feels-like as the current temperature, the target, the mode and the fan speed |
| Room temperature | Air temperature, averaged when the room has several sensors |
| Feels like | What the room feels like |
| Outdoor adjustment | How much recent weather is changing the number |
| Status | What the AC is doing, in a word |
| Enabled (switch) | Local Warming on or off for the room |
| Resume (button) | Gives the room back to Local Warming: mode and fan to Auto |
| Switch now (button) | Skips the wait between heating and cooling, once |

The status is one of these:

| Status | Meaning |
|---|---|
| Cooling, Heating, Fan only | What the AC is doing |
| Cooling soon, Heating soon | Waiting to switch between heating and cooling |
| Idle | In Auto, and the AC is resting because the room is comfortable |
| Manual | Someone chose the mode or the fan speed |
| Away | Everyone is out, so the AC is off |
| Off | The room is off |
| No reading | No temperature reading for 10 minutes, so the AC is off until one is back |
| Offline | The AC isn't responding. Local Warming carries on when it's back |
| Stopped | A safety stop. See below |
| Disabled | Local Warming is off for the room, and the AC works as normal |

For automations, every change to a room's target, mode or fan speed fires a `local_warming_change` event, and each change shows in the logbook in plain words.

## Settings

All settings are in the panel. The defaults suit most houses, so start with them. Set one for the house and every room follows; a room can have its own value.

| Setting | Default | What it does |
|---|---|---|
| In warm weather, cool when over by | 0.5 °C | How far over the target it can feel before cooling starts |
| In warm weather, heat when under by | 2 °C | How far under the target it can feel before heating starts |
| In cold weather, heat when under by | 0.5 °C | How far under the target it can feel before heating starts |
| In cold weather, cool when over by | 2 °C | How far over the target it can feel before cooling starts |
| What people do here | Sitting | Sleeping, Sitting or Moving about. Changes how much humidity and air movement count |
| Temperature range | 16 to 28 °C | The lowest and highest anyone can pick, and the limits of what the AC is sent |
| Wait after everyone leaves | 5 minutes | How long everyone is out before the AC goes off |
| Adjust for the weather | On | After hot days rooms are kept a bit warmer; after cold days, a bit cooler |
| Strength | 0.15 | Change inside for each 1° change outside |
| No adjustment at | 20 °C | The recent outdoor average that changes nothing. At or above it, the weather counts as warm |
| Largest adjustment | 2 °C | The most the weather can move a room, warmer or cooler |
| Fan on hot days | On | Runs the fan in a comfortable room when it's hotter outside |
| Hotter outside by | 2 °C | How much hotter outside before that fan starts |
| The AC blows on where people sit | Off | For a room where it does. Air movement then counts for more |
| Wait between heating and cooling | 5 minutes | Protects the AC's compressor |

A house that uses °F gets its own round defaults, such as targets from 60 to 82 °F, and cooling in warm weather from 1 °F over the target.

Updating from a version with one Comfortable range setting keeps your value: it becomes the two near distances (cooling in warm weather, heating in cold weather). Set all four to the same number to start the AC either way at that distance, whatever the weather.

## When something needs a look

Sensors run flat and ACs drop off the Wi-Fi. It happens. Local Warming raises a Home Assistant repair and says what happens next.

- **A room's temperature sensors all stop sending readings.** Local Warming leaves the AC as it is for 10 minutes, then turns it off. It picks up again once a sensor is back.
- **The AC stops responding for 10 minutes.** Local Warming carries on when it's back.
- **Safety stop.** If Local Warming ever changes one AC too often (more than 6 mode changes or 20 commands in 10 minutes), it turns that AC off and stops, to protect it. The room shows Stopped. Check that nothing else is changing the AC, such as an automation or the AC's own schedule, then press **Start again** on the room's card.

Restarts are safe. Each room's target and choices are saved, and Local Warming works everything out again from what the AC and sensors say when Home Assistant comes back.

## What's next

Version 1 does one job: hold what a room feels like. Two things are planned for after it. No dates, because each waits until version 1 works well in a real house.

- **Presence sensors.** Knowing whether someone is actually in a room, and that they just walked in from the heat.
- **Electricity use and cost.** Getting a room comfortable for less power and less money.

## Good to know

- One AC per room. Rooms with two units, and ducted systems where one AC serves several rooms, aren't supported yet.
- The panel is in English for now.
- This is a beta. The comfort defaults come from published research and are still being tuned in a real house.
- Each room keeps a history of its changes so a later version can learn from it. It's stored in Home Assistant's own storage, included in your backups, and deleted when you remove the room. Admins can read it under **Events** in the panel.

## Feedback

I built Local Warming for my own house and I'm sharing it because other people might get something out of it too. If it makes your place more comfortable, that's the whole reason it's here, and I'd love to hear about it.

Ideas, questions and things that don't look right are all welcome in [issues](https://github.com/lebronaire/local-warming/issues). So is "it kept the bedroom too warm on Tuesday": that kind of report is how the defaults get better.

If something looks off, it helps to attach the diagnostics download: **Settings → Devices & services → Local Warming → Download diagnostics**. It holds your settings, room names and each room's history, so read it through before posting it publicly.

## Use at your own risk

Local Warming is free for anyone to use, change and share. It controls real AC units, so please read this first.

- It comes as is, with no warranty of any kind.
- Anyone who installs or uses it takes on all the risks of doing so.
- The authors and contributors accept no responsibility for errors, damage, loss or cost of any kind that comes from using it. That includes damage to AC units and other equipment, power bills, and rooms that end up too hot or too cold.

The full legal terms are in [LICENSE](LICENSE), sections 7 and 8. Where this section and the licence differ, the licence applies.

## Licence

Copyright 2026 Lebronaire.

Local Warming is released under the [Apache License, Version 2.0](LICENSE).
