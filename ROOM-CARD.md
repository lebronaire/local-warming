# Make the room card yours

Local Warming's room card shows one room at a glance. Adding it to a dashboard is covered in the [README](README.md#the-room-card). This page is about changing how it looks.

The card is built to be restyled without touching its file. There are three ways in, lightest first. Use the lightest one that does the job.

## 1. Theme variables

Every colour and size is a CSS variable with a default. Set one in your Home Assistant theme and every room card follows. Nothing extra to install.

```yaml
my-theme:
  lw-color-cool: "#0077b6"
  lw-color-heat: "#d00000"
  lw-room-feels-like-size: 64px
  lw-room-tint: 12%
```

The card also uses your theme's own text colours, card background and `ha-card` styling, so it matches the rest of the dashboard before you change anything.

<details>
<summary>All the variables</summary>

Colours, one per status:

| Variable | Status | Default |
|---|---|---|
| `--lw-color-comfortable` | The comfortable range on the bar | `#22b35e` |
| `--lw-color-cool` | Cooling, Cooling soon | `#1e8cf5` |
| `--lw-color-heat` | Heating, Heating soon | `#f2622b` |
| `--lw-color-fan-only` | Fan only | `#14b8a6` |
| `--lw-color-manual` | Manual | `#e5458c` |
| `--lw-color-away` | Away | `#8b5cf6` |
| `--lw-color-offline` | Offline, Stopped and No reading | `#f5a524` |
| `--lw-color-quiet` | Off, Idle and Disabled, unless set below | `#8a8a8a` |
| `--lw-color-off`, `--lw-color-idle`, `--lw-color-normal-ac` | Off, Idle, Disabled, one at a time | `--lw-color-quiet` |

Sizes and the rest:

| Variable | What it changes | Default |
|---|---|---|
| `--lw-room-padding` | Space inside the card | `12px` |
| `--lw-room-gap` | Space between the card's rows | `8px` |
| `--lw-room-feels-like-size` | The feels-like number | `40px` |
| `--lw-room-status-size` | The status, the card's heading | `17px` |
| `--lw-room-target-size` | The target number | `20px` |
| `--lw-room-reason-size` | The line saying why the AC is doing what it is | `13px` |
| `--lw-room-tint` | How much of the status colour washes the card's background | `20%` |
| `--lw-room-background` | The card's background, before the colour washes over it | the theme's card background |
| `--lw-room-text-color` | The card's text | the theme's main text colour |
| `--lw-room-status-text-color` | Text on the chosen mode or fan speed | `#fff` |
| `--lw-room-muted-color` | Quieter text | the theme's secondary text colour |
| `--lw-room-raised-color` | Background of buttons and the range bar | a faint tint of the text colour |

If the card's text is hard to read on a dashboard, the theme's card background and text colour don't go together. Set `--lw-room-background`, `--lw-room-text-color` and `--lw-room-muted-color` in that theme.

</details>

## 2. Class names, with card-mod

For anything a variable doesn't cover, every piece of the card has its own class. With [card-mod](https://github.com/thomasloven/lovelace-card-mod) installed:

```yaml
type: custom:local-warming-room-card
entity: climate.lounge_room_local_warming
card_mod:
  style: |
    .lw-room__range { display: none; }
    .lw-room__status { text-transform: uppercase; letter-spacing: .08em; }
    .lw-room--cool .lw-room__feels-like { font-weight: 700; }
```

That hides the comfortable range, puts the status in capitals, and makes the number bold while the room is cooling.

The names follow one pattern. `lw-room` is the card, `lw-room__piece` is one piece of it, and `lw-room--variation` is the card in a particular state. Inside the card, `--lw-room-accent` holds the colour for the room's current status, ready to use in your own rules.

<details>
<summary>All the class names</summary>

The card and its variations:

| Class | When |
|---|---|
| `lw-room` | Always |
| `lw-room--cool`, `--heat`, `--fan-only`, `--cool-soon`, `--heat-soon`, `--manual`, `--away`, `--off`, `--idle`, `--offline`, `--stopped`, `--no-reading`, `--normal-ac` | The room's status. `no-reading` is a room with no temperature reading for 10 minutes. `normal-ac` is Disabled: Local Warming is off for the room |
| `lw-room--tone-lively`, `--tone-quiet`, `--tone-alert` | How loud the card is. Lively: the AC is working, or someone chose the mode. Quiet: the AC is resting. Alert: the AC needs a look |
| `lw-room--disabled` | Local Warming is off for the room |

The pieces, top to bottom:

| Class | What it is |
|---|---|
| `lw-room__header` | The top row: status, mode and fan, or the choices while they are open |
| `lw-room__status` | The status, sized as the card's heading. `lw-room__status-icon` is its icon and `lw-room__status-text` its words |
| `lw-room__wait` | The status while it counts down: the wait between heating and cooling, or the wait before Away |
| `lw-room__countdown` | The time left |
| `lw-room__details` | Mode, fan and Switch now, on the right of the top row |
| `lw-room__detail` | One detail: `lw-room__detail--mode`, `--fan`, `--humidity` |
| `lw-room__action` | The Switch now button |
| `lw-room__choices` | The choices for mode or fan speed: `lw-room__choices--mode`, `--fan` |
| `lw-room__choice` | One choice. `lw-room__choice--chosen` is the room's own |
| `lw-room__close` | Closes the choices without picking |
| `lw-room__readout` | The row with feels-like, humidity and the target |
| `lw-room__feels-like` | The feels-like number |
| `lw-room__target` | The target and its two buttons |
| `lw-room__target-value` | The target number |
| `lw-room__step` | A − or + button: `lw-room__step--down`, `lw-room__step--up` |
| `lw-room__range` | The comfortable-range bar |
| `lw-room__range-band` | The comfortable range on the bar |
| `lw-room__range-dot` | Where it feels like now |
| `lw-room__reason` | One line under the bar saying why the AC is doing what it is, for a room in Auto |
| `lw-room__offline` | The message while the AC isn't responding, or while the room has no temperature reading |
| `lw-room__stopped` | The message after a safety stop, with Start again beside it |
| `lw-room__message` | "Loading…", or a note when the card can't find its room |

</details>

## 3. Parts and attributes, from your own CSS

For people who write their own dashboard code. Every piece is also a CSS `part`, named like its class without the `lw-room__` prefix, and the card carries the room's status and tone as attributes:

```css
local-warming-room-card[state="heat"]::part(feels-like) { font-style: italic; }
local-warming-room-card[tone="quiet"] { opacity: .8; }
```

`state` is one of `cool`, `heat`, `fan_only`, `cool_soon`, `heat_soon`, `manual`, `away`, `off`, `idle`, `offline`, `stopped`, `no_reading` or `normal_ac`. `tone` is `lively`, `quiet` or `alert`.

All of these names are a promise: they won't change without a note in the release.
