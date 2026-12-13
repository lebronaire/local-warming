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

Your AC's remote holds the air at a number. Whether that number is comfortable depends on the day: 22 is sticky when it's humid and a bit fresh after a hot week. So someone picks up the remote. Then someone else does.

Local Warming is a Home Assistant integration that holds what a room *feels like* instead. It reads the room (temperature, humidity, the AC's fan) and the actual weather outside, right now and over the last several days. Every decision about the AC comes from all of it together. The aim is a room that feels right, for less power than the remote would use.

It's free and runs on your own Home Assistant. Each room is a standard `climate` entity, so the cards and voice assistant you already use work with it.

<p align="center">
  <img alt="One target of 22 on three different days. After a cold, dry week the air is held at 20.7 °C. In a mild week it is held at 22 °C. After a hot, sticky week it is held at 23.1 °C. All three feel like 22." width="780" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/feels-like.svg">
</p>

## What the remote can't do

<p align="center">
  <img alt="The History chart on a room's page over 24 hours: what the room felt like, its temperature, its target and the weather outside, with shaded bands where the AC cooled or ran its fan. A dotted line carries on from now and is marked with the time cooling would start." width="720" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/room-history.png">
</p>

<p align="center"><em>One room over a day: outside went from 16 °C to 28 °C, the room stayed close to its target, and the AC rested all night. The dotted line is where the room is heading.</em></p>

- **Watch where the room is heading.** A wall controller only knows the air at its own sensor, so its Auto holds one temperature from both sides and can end up heating a room it just cooled. Local Warming keeps each room's last half hour of readings. A room that's a little warm and already cooling down by itself is left alone. So is a room the AC has just cooled a little too far: it isn't heated straight after.
- **Mean the same thing every day.** 22 on the remote is one room on a muggy afternoon and another on a dry winter night. Set 22 here and it feels like 22 on both.
- **Use less power.** A remote runs the AC until someone remembers it. Local Warming rests the AC while the room is comfortable, tries the fan before the compressor, leaves a room alone while it is getting there by itself, and turns it off when everyone is out. Using less is a goal we build towards; measuring it is planned.
- **Say what it's doing.** A wall controller shows a number and a mode. The room card says whether the AC is cooling, resting or about to start, and what it is waiting for.
- **Take orders from a dashboard, a voice or an automation.** Any thermostat card works, and each room's page lists every change and who made it.

And what it keeps:

- **The remote still works.** Press 20 on it and the room's target becomes 20. Local Warming never changes a person's choice back.
- **Nothing leaves the house.** No account and no cloud service of its own. Your readings and history stay in Home Assistant.

## How it knows what a room feels like

| What | Where it comes from |
|---|---|
| Room temperature | The sensors you pick for the room, averaged if there are several |
| Humidity | Humidity sensors in the room (optional) |
| Air movement | The AC's fan speed |
| The weather | Outside right now and over the last several days, from a weather forecast or an outdoor sensor (optional) |

At 50% humidity, in still air, after a mild week, a room that feels like 22 has an air temperature of 22 °C. Humid air feels warmer and moving air feels cooler. People also dress for the week and get used to it, so after hot days the same target is held with slightly warmer air, and it feels the same.

The sums are Standard Effective Temperature from ASHRAE 55, the comfort standard used for buildings. The family only ever sees "Feels like 22".

## What you need

- Home Assistant 2026.11 or newer.
- [HACS](https://hacs.xyz/), for the install below.
- Each AC already in Home Assistant as a `climate` entity. One AC per room.
- At least one temperature sensor for each room. The AC's own reading works. With several, a room carries on if one drops out.

Optional, and worth having:

- **A humidity sensor in each room.** Without one, humidity and air movement are left out of feels-like, and Auto never uses fan only.
- **A weather forecast or an outdoor temperature sensor.** Without one Local Warming can't see outside, so it treats every day the same. Any weather integration works.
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
2. Open **Local Warming** in the sidebar, the admin-only panel that holds every room and every setting.
3. Choose **Add a room** and give it a name, its AC and its sensors. You pick them; Local Warming never guesses. Temperature sensors do best away from the AC and the sun.
4. Match the AC's fan speeds to Local Warming's five, Quiet to Turbo. AC brands name them differently, and common names are filled in for you.
5. Save. Local Warming starts looking after the room straight away.

<p align="center">
  <img alt="Adding a room in the Local Warming panel: its name, its AC, its temperature and humidity sensors, and its fan speeds." width="520" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/add-room.png">
</p>

6. Open the **Settings** tab for the house and pick:
   - **Weather:** a weather forecast or an outdoor sensor. A sensor is more accurate.
   - **People:** who the rooms follow for turning off when everyone is out. A room can pick its own.
   - **Your AC:** the lowest and highest temperature the AC takes. Home Assistant often shows a wider range than the AC accepts, so check on the AC itself.

Repeat steps 3 to 5 for each room.

## Everyday use

Each room gets a thermostat with a fire icon. Its temperature is what the room feels like, and the number you set is what it should feel like. "Set the lounge room to 22" works by voice.

| Mode | What happens |
|---|---|
| Auto | Local Warming chooses heating, cooling or fan only, and rests the AC while the room is comfortable. |
| Heat, Cool, Fan only | The AC stays in that mode. Local Warming still sets the AC's temperature and fan speed to reach the target. |
| Off | The AC is off and stays off. |

- **Manual.** A mode or fan speed someone picks, on the thermostat or the remote, is kept, and the room shows Manual. Picking Auto gives the room back to Local Warming, with the target where they left it.
- **Away.** Once everyone a room follows has been out for a few minutes, its AC goes off. It comes back in Auto when one of them gets home.
- **It says why.** In Auto the room card has a line such as "Cooling until it feels like 22°." The Status sensor carries it as its `reason` attribute.
- **Fan on hot days.** Auto does the least that works: when it is noticeably hotter outside than the room feels, a comfortable room gets only the AC's fan, on its lowest speed.
- **Normal AC.** Each room has a Local Warming switch. Turn it off and the thermostat sets the AC directly, like any other.

<details>
<summary>The finer points</summary>

- **Getting there by itself** means the room feels at least 0.1 °C closer to its target than half an hour ago, with the AC not heating or cooling in that time. Such a room is left alone until it is 2 °C off. So is a room the AC heated or cooled past its target in the last hour. Both distances are settings, and the room card says which applies ("Cooling down by itself. Cooling starts at 24°."). After a restart there is nothing to compare with yet, so the AC starts at the nearer distance.
- **Heating soon, Cooling soon.** Going straight from heating to cooling can damage an AC, so Auto waits a few minutes first. The room card counts down and says why. **Switch now** skips the wait once.
- **Away.** Until the AC goes off, the room card counts down ("Away in 4:32"). Turn a room on from your phone while everyone is out and it stays on. With nobody home to press the remote, a change on the AC itself doesn't count, and the AC goes off again.
- **Fan on hot days** needs an AC with a fan only mode and a weather forecast or outdoor sensor.
- **Normal AC.** Turn the switch on again and the room goes back to Auto with its earlier target.

</details>

A remote can't tell you what happened while you were out. Each room's page in the panel opens with its history chart, [pictured above](#what-the-remote-cant-do). Under the chart the page breaks the number down into air, humidity, fan and the weather lately, and lists every change and who made it, which settles a surprising number of arguments.

<p align="center">
  <img alt="Part of a room's page in the Local Warming panel. The room is idle and feels like 22.3, and a line says cooling starts at 22.5 and heating at 21.5. Four tiles show why it feels that way: air 22, humidity 58%, fan Low, and outside lately 24.1, which makes it feel 0.4 cooler." width="440" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/room-page.png">
</p>

## Use your own cards

A room's thermostat is a standard `climate` entity, so every card that works with a thermostat works with Local Warming. Point it at the room's Local Warming thermostat, and leave the AC's own entity off the dashboard.

```yaml
type: thermostat
entity: climate.lounge_room_local_warming
```

<details>
<summary>Bubble Card and Mushroom</summary>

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

</details>

Each room also has sensors and buttons for your own cards, listed under [What each room gets](#what-each-room-gets).

<p align="center">
  <img alt="A Bubble Card climate card showing a room that is cooling, with its target of 21 °C." width="500" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/own-cards.png">
</p>

## The room card

Local Warming's own card is optional. It shows what the AC is doing, what the room feels like, the target with − and +, the comfortable range as a green band, and a line saying why. Tap the mode or the fan speed to change it. The card takes its colour from what the AC is doing, so a dashboard of rooms reads from across the kitchen.

<p align="center">
  <img alt="The Local Warming room card for a room that is cooling: it feels like 21.7 at 70% humidity, the target is 21, a green band shows the comfortable range, and a line under it says it is cooling until it feels like 21." width="420" src="https://raw.githubusercontent.com/lebronaire/local-warming/main/images/room-card.png">
</p>

Edit a dashboard, add a card and search for **Local Warming room**. Or in YAML:

```yaml
type: custom:local-warming-room-card
entity: climate.lounge_room_local_warming
```

`entity` is the only setting. The card doesn't show the room's name, so put it under a heading.

Colours come from your Home Assistant theme. Theme variables, class names for card-mod and CSS parts are listed in [ROOM-CARD.md](ROOM-CARD.md).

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

Every change to a room's target, mode or fan speed fires a `local_warming_change` event and shows in the logbook in plain words.

<details>
<summary>Every status</summary>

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
| Stopped | A safety stop. See [When something needs a look](#when-something-needs-a-look) |
| Disabled | Local Warming is off for the room, and the AC works as normal |

</details>

## Settings

All settings are in the panel, and the defaults suit most houses. Set one for the house and every room follows; a room can have its own value.

<details>
<summary>Every setting and its default</summary>

| Setting | Default | What it does |
|---|---|---|
| Cool or heat when off by | 0.5 °C | How far from the target it can feel, over or under, before the AC starts |
| While the room is getting there by itself, wait until off by | 2 °C | How far off a room cooling down or warming up by itself can get before the AC starts. The same for a room the AC has just heated or cooled past its target |
| What people do here | Sitting | Sleeping, Sitting or Moving about. Changes how much humidity and air movement count |
| Temperature range | 16 to 28 °C | The lowest and highest anyone can pick, and the limits of what the AC is sent |
| Wait after everyone leaves | 5 minutes | How long everyone is out before the AC goes off |
| Adjust for the weather | On | After hot days rooms are kept a bit warmer; after cold days, a bit cooler |
| Strength | 0.15 | Change inside for each 1° change outside |
| No adjustment at | 20 °C | The recent outdoor average that changes nothing |
| Largest adjustment | 2 °C | The most the weather can move a room, warmer or cooler |
| Fan on hot days | On | Runs the fan in a comfortable room when it's hotter outside |
| Hotter outside by | 2 °C | How much hotter outside before that fan starts |
| The AC blows on where people sit | Off | For a room where it does. Air movement then counts for more |
| Wait between heating and cooling | 5 minutes | Protects the AC's compressor |

A house that uses °F gets its own round defaults, such as targets from 60 to 82 °F, and an AC that starts 1 °F from the target.

Updating from a version with one Comfortable range setting keeps your value: it becomes "Cool or heat when off by". Set both distances to the same number to start the AC at that distance every time, as an ordinary thermostat does.

</details>

## When something needs a look

Sensors run flat and ACs drop off the Wi-Fi. Local Warming raises a Home Assistant repair and says what happens next.

- **A room's temperature sensors all stop sending readings.** Local Warming leaves the AC as it is for a few minutes, then turns it off. It picks up again once a sensor is back.
- **The AC stops responding for a while.** Local Warming carries on when it's back.
- **Safety stop.** If Local Warming ever changes one AC too often in a few minutes, it turns that AC off and stops, to protect it. The room shows Stopped. Check that nothing else is changing the AC, such as an automation or the AC's own schedule, then press **Start again** on the room's card.

<details>
<summary>The exact limits</summary>

- No temperature reading: the AC is left as it is for 10 minutes, then turned off.
- AC not responding: the repair is raised after 10 minutes.
- Safety stop: more than 6 mode changes or 20 commands in 10 minutes.

</details>

Restarts are safe. Local Warming saves each room's target and choices and works everything else out afresh from what the AC and sensors say, so a restart or a missed event can't leave a room out of sync.

## Good to know

- This is a beta. The comfort defaults come from published research and are still being tuned in a real house.
- One AC per room. Rooms with two units, and ducted systems where one AC serves several rooms, aren't supported yet.
- The panel is in English for now.
- The chart on a room's page reads Home Assistant's own history, so it goes back as far as that is kept and starts empty on a new room.
- Each room keeps a history of its changes so a later version can learn from it. It's stored in Home Assistant's own storage, included in your backups, and deleted when you remove the room. Admins can read it under **Events** in the panel.
- Planned for after version 1, with no dates: presence sensors, to know whether someone is actually in a room, and electricity use and cost.

## Feedback

I built Local Warming for my own house and I'm sharing it because other people might get something out of it too. If it makes your place more comfortable, I'd love to hear about it.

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
