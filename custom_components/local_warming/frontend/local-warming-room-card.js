// The Local Warming room card.
// One room on any dashboard, and the same card the Local Warming panel shows for each room.
// Displays and sends only: what it shows comes from the local_warming/subscribe_room
// command, and changes go through the room's own thermostat and its Switch now button.
// No build step.

const CARD = "local-warming-room-card";
const RETRY_AFTER = 30000; // ms before a card that couldn't get its room asks again
const DOMAIN = "local_warming";

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );

// Time left until a moment, as 4:32: the wait between heating and cooling, or until Away.
const countdown = (iso) => {
  const seconds = Math.max(0, Math.ceil((new Date(iso) - Date.now()) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

const icon = (name, element) =>
  `<ha-icon class="lw-room__${element}" part="${element}" icon="mdi:${name}"></ha-icon>`;

const MODE_ICONS = {
  auto: "thermostat-auto", heat_cool: "sun-snowflake-variant", cool: "snowflake", heat: "fire",
  fan_only: "fan", off: "power", dry: "water-percent",
};
// Words for a choice Home Assistant has none for.
const words = (value) => {
  const text = String(value).replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};
const STATE_ICONS = {
  cool: "snowflake", heat: "fire", fan_only: "fan", manual: "hand-back-right",
  cool_soon: "clock-outline", heat_soon: "clock-outline",
  away: "exit-run", normal_ac: "power-plug", off: "power", idle: "pause", offline: "wifi-off",
  stopped: "hand-back-left", no_reading: "thermometer-off",
};
// How loud the card is: lively while the AC works,
// quiet when Local Warming has stepped back, alert when the AC needs someone to look.
const STATE_TONES = {
  cool: "lively", heat: "lively", fan_only: "lively", manual: "lively",
  cool_soon: "lively", heat_soon: "lively",
  away: "quiet", normal_ac: "quiet", off: "quiet", idle: "quiet",
  offline: "alert", stopped: "alert", no_reading: "alert",
};

// Class names follow BEM: the block is lw-room, its pieces are lw-room__piece, and
// variations are lw-room--variation or lw-room__piece--variation. Every piece is also
// a part of the same name (::part(name)). Colours and sizes are --lw-… variables, each
// with a default here, so a theme or card-mod can change one without touching the rest.
const STYLE = `
  :host { display: block; container-type: inline-size; }
  * { box-sizing: border-box; }
  button { font: inherit; color: inherit; }

  .lw-room {
    --lw-room-accent: var(--lw-color-quiet, #8a8a8a);
    --_muted: var(--lw-room-muted-color, var(--secondary-text-color));
    /* The card's own surface and text. A theme whose cards and text don't go together
       (white cards under white headings, say) sets these two for the room card. */
    --_text: var(--lw-room-text-color, var(--primary-text-color));
    --_surface: var(--lw-room-background, var(--card-background-color));
    --_raised: var(--lw-room-raised-color, color-mix(in srgb, var(--_text) 7%, transparent));
    display: flex; flex-direction: column; gap: var(--lw-room-gap, 8px);
    height: 100%; padding: var(--lw-room-padding, 12px);
    color: var(--_text); cursor: pointer;
    background: var(--lw-room-background, var(--ha-card-background, var(--card-background-color, #fff)));
  }
  .lw-room--cool, .lw-room--cool-soon { --lw-room-accent: var(--lw-color-cool, #1e8cf5); }
  .lw-room--heat, .lw-room--heat-soon { --lw-room-accent: var(--lw-color-heat, #f2622b); }
  .lw-room--fan-only { --lw-room-accent: var(--lw-color-fan-only, #14b8a6); }
  .lw-room--manual { --lw-room-accent: var(--lw-color-manual, #e5458c); }
  .lw-room--away { --lw-room-accent: var(--lw-color-away, #8b5cf6); }
  .lw-room--offline, .lw-room--stopped, .lw-room--no-reading { --lw-room-accent: var(--lw-color-offline, #f5a524); }
  .lw-room--off { --lw-room-accent: var(--lw-color-off, var(--lw-color-quiet, #8a8a8a)); }
  .lw-room--idle { --lw-room-accent: var(--lw-color-idle, var(--lw-color-quiet, #8a8a8a)); }
  .lw-room--normal-ac { --lw-room-accent: var(--lw-color-normal-ac, var(--lw-color-quiet, #8a8a8a)); }

  .lw-room--tone-lively {
    background: color-mix(in srgb, var(--lw-room-accent) var(--lw-room-tint, 20%), var(--_surface));
    border: 1px solid color-mix(in srgb, var(--lw-room-accent) 55%, transparent);
  }
  .lw-room--tone-alert {
    background: color-mix(in srgb, var(--lw-room-accent) 10%, var(--_surface));
    border: 1.5px dashed var(--lw-room-accent);
  }
  .lw-room--disabled { opacity: .5; filter: grayscale(1); }

  /* The top row: what is happening on the left, mode and fan on the right. The card
     doesn't name its room: a dashboard's own heading, or the panel's title row, does.
     So the status is the card's heading, sized like one. Its words stay in the text
     colour and only its icon takes the accent, which is too pale to read as words.
     One height whatever it holds, so cards side by side line up. */
  .lw-room__header { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; min-height: 36px; }
  .lw-room__status { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; font-size: var(--lw-room-status-size, 17px); font-weight: 500; }
  .lw-room__status-icon { --mdc-icon-size: 20px; color: var(--lw-room-accent); }
  /* When the top row would spill onto a second one (_fit): the status keeps its icon
     and any countdown and drops its words. */
  .lw-room__header--tight { flex-wrap: nowrap; }
  .lw-room__header--tight .lw-room__status, .lw-room__header--tight .lw-room__details { flex: none; }
  .lw-room__header--tight .lw-room__details { flex-wrap: nowrap; }
  .lw-room__header--tight .lw-room__status-text { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .lw-room__countdown { font-variant-numeric: tabular-nums; }

  .lw-room__readout { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 8px 10px; }
  .lw-room__feels-like { font-size: var(--lw-room-feels-like-size, 40px); font-weight: 300; line-height: 1; }
  .lw-room--tone-lively .lw-room__feels-like { color: var(--lw-room-accent); font-weight: 400; }
  .lw-room--tone-quiet .lw-room__feels-like { color: var(--_muted); }

  .lw-room__target { margin-left: auto; display: flex; align-items: center; gap: 2px; font-size: var(--lw-room-target-size, 20px); }
  .lw-room__target-value { min-width: 2.4em; text-align: center; }
  .lw-room__step {
    flex: none; width: 36px; height: 36px; border: 0; border-radius: 50%; cursor: pointer;
    display: flex; align-items: center; justify-content: center; background: var(--_raised);
  }
  .lw-room__step:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .lw-room__step[disabled] { opacity: .4; cursor: default; }
  .lw-room__step-icon { --mdc-icon-size: 22px; }

  .lw-room__range { position: relative; height: 6px; margin: 2px 0; border-radius: 3px; background: var(--_raised); }
  .lw-room__range-band {
    position: absolute; top: 0; bottom: 0; border-radius: 3px;
    background: color-mix(in srgb, var(--lw-color-comfortable, #22b35e) 35%, transparent);
  }
  .lw-room__range-dot {
    position: absolute; top: 50%; width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%;
    background: var(--lw-room-accent); border: 3px solid var(--_surface);
  }
  .lw-room__reason { font-size: var(--lw-room-reason-size, 13px); line-height: 1.35; color: var(--_muted); }
  /* A changed target slides the bar along rather than jumping. */
  .lw-room__range-band, .lw-room__range-dot { transition: left .3s ease-out, width .3s ease-out; }
  @media (prefers-reduced-motion: reduce) {
    .lw-room__range-band, .lw-room__range-dot { transition: none; }
  }

  .lw-room__details { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-left: auto; }
  .lw-room__detail { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; font-size: 14px; }
  .lw-room__detail-icon { --mdc-icon-size: 16px; }
  /* Mode and fan are buttons: a tap swaps the top row for their choices. */
  button.lw-room__detail { border: 0; cursor: pointer; min-height: 36px; padding: 0 8px; border-radius: 8px; background: var(--_raised); }
  button.lw-room__detail:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .lw-room__detail-arrow { --mdc-icon-size: 16px; margin: 0 -4px; color: var(--_muted); }
  /* Humidity is only read, so it sits by the feels-like number as plain words. */
  .lw-room__detail--humidity { color: var(--_muted); padding-bottom: 3px; }

  .lw-room__choices { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; }
  .lw-room__choice {
    display: inline-flex; align-items: center; gap: 4px; white-space: nowrap;
    border: 0; border-radius: 999px; padding: 0 12px; min-height: 36px; cursor: pointer;
    font-size: 14px; background: var(--_raised);
  }
  .lw-room__choice:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .lw-room__choice--chosen { background: var(--lw-room-accent); color: var(--lw-room-status-text-color, #fff); font-weight: 500; }
  .lw-room__choice[disabled] { opacity: .5; cursor: default; }
  .lw-room__choice-icon { --mdc-icon-size: 18px; }
  .lw-room__close {
    flex: none; align-self: flex-start; width: 36px; height: 36px; border: 0; border-radius: 50%; cursor: pointer;
    display: flex; align-items: center; justify-content: center; background: transparent; color: var(--_muted);
  }
  .lw-room__close:hover { background: var(--_raised); }
  .lw-room__close-icon { --mdc-icon-size: 20px; }

  .lw-room__action {
    display: inline-flex; align-items: center; justify-content: center; gap: 4px; white-space: nowrap;
    border: 0; border-radius: 8px; padding: 0 10px; min-height: 36px; cursor: pointer;
    font-size: 14px; font-weight: 500; background: var(--_raised);
  }
  .lw-room__action:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .lw-room__action[disabled] { opacity: .5; cursor: default; }
  .lw-room__action-icon { --mdc-icon-size: 18px; }

  .lw-room__stopped { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; font-size: 14px; line-height: 1.4; color: var(--_muted); }
  .lw-room__stopped-text { flex: 1 1 12em; }
  .lw-room__offline { display: flex; gap: 12px; align-items: center; padding: 4px 0; font-size: 14px; line-height: 1.4; color: var(--_muted); }
  .lw-room__offline-icon { --mdc-icon-size: 28px; flex: none; }
  .lw-room__message { margin: 0; font-size: 14px; color: var(--_muted); }

  /* A narrow card, such as half a dashboard column: a size down, and no humidity,
     so the target stays beside the feels-like number. */
  @container (max-width: 340px) {
    .lw-room { padding: var(--lw-room-padding, 10px); }
    .lw-room__feels-like { font-size: var(--lw-room-feels-like-size, 34px); }
    .lw-room__target { font-size: var(--lw-room-target-size, 18px); }
    .lw-room__step { width: 34px; height: 34px; }
    .lw-room__step-icon { --mdc-icon-size: 20px; }
    .lw-room__detail--humidity { display: none; }
  }
`;

const dashed = (state) => state.replaceAll("_", "-");

class LocalWarmingRoomCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._room = null;
    this.shadowRoot.addEventListener("click", (event) => this._click(event));
  }

  // --- Home Assistant hands the card these ---

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { filter: { integration: DOMAIN, domain: "climate" } } } },
      ],
      computeLabel: () => "Room",
      computeHelper: () => "The room's Local Warming thermostat.",
    };
  }

  static getStubConfig(hass) {
    const first = Object.values(hass.entities ?? {}).find(
      (entity) => entity.platform === DOMAIN && entity.entity_id.startsWith("climate."),
    );
    return { entity: first?.entity_id ?? "" };
  }

  setConfig(config) {
    if (!config?.entity) throw new Error("Pick a room's Local Warming thermostat.");
    const changed = config.entity !== this._config?.entity;
    this._config = config;
    if (changed) {
      this._stop();
      this._room = null;
      this._message = null;
      this._open = null;
      this._failed = 0;
      this._start();
    }
  }

  set hass(hass) {
    const before = this._hass?.states[this._room?.thermostat_entity];
    this._hass = hass;
    if (!this._listening) this._start();
    // The − and + follow the thermostat's own target and limits.
    if (this._room && before !== hass.states[this._room.thermostat_entity]) this._render();
  }

  // The Local Warming panel hands each card its room, in place of the card asking for it.
  set room(room) {
    this._given = true;
    this._show(room);
  }

  getCardSize() {
    return 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" }; // a full column by default; half still fits
  }

  connectedCallback() {
    this._failed = 0;
    this._start();
    this._render();
    // A card that changes width (a rotated phone, a resized window) is fitted again.
    this._resized ??= new ResizeObserver(() => this._fit());
    this._resized.observe(this);
  }

  disconnectedCallback() {
    this._resized?.disconnect();
    this._stop();
    clearInterval(this._ticking);
    this._ticking = null;
  }

  // --- The room, kept up to date ---

  _start() {
    if (this._given || this._listening || Date.now() - (this._failed ?? 0) < RETRY_AFTER || !this._hass || !this._config || !this.isConnected) return;
    const listening = (this._listening = this._hass.connection.subscribeMessage((room) => this._show(room), {
      type: `${DOMAIN}/subscribe_room`,
      entity_id: this._config.entity,
    }));
    listening.catch((err) => {
      if (this._listening !== listening) return;
      this._listening = null;
      this._failed = Date.now(); // asked again later, not on every update from Home Assistant
      this._message = err.code === "unknown_command" ? "Local Warming isn't running right now." : err.message;
      this._render();
    });
  }

  _stop() {
    this._listening?.then((stop) => stop()).catch(() => {});
    this._listening = null;
  }

  _show(room) {
    this._room = room;
    this._message = null;
    this._render();
  }

  // --- What it shows ---

  _render() {
    const room = this._room;
    if (!room) {
      this.shadowRoot.innerHTML = `<style>${STYLE}</style>
        <ha-card class="lw-room lw-room--tone-quiet" part="card">
          <p class="lw-room__message" part="message">${esc(this._message ?? "Loading…")}</p>
        </ha-card>`;
      return;
    }
    const state = room.state;
    const tone = STATE_TONES[state];
    this.setAttribute("state", state);
    this.setAttribute("tone", tone);
    const before = this._placed();
    const focused = this._focused();
    const classes = ["lw-room", `lw-room--${dashed(state)}`, `lw-room--tone-${tone}`];
    if (!room.in_control) classes.push("lw-room--disabled");
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <ha-card class="${classes.join(" ")}" part="card" role="group" aria-label="${esc(room.name)}">
        ${this._header(room)}
        ${!room.in_control ? "" : !room.ac.available ? this._offline() : room.state === "stopped" ? this._stopped(room) : room.state === "no_reading" ? this._noReading() : this._body(room)}
      </ha-card>`;
    // Home Assistant's ha-card draws itself a moment after it is made, and until it
    // has, nothing in it has a size to measure.
    const card = this.shadowRoot.querySelector("ha-card");
    (card.updateComplete ?? Promise.resolve()).then(() => this._fit());
    this._slide(before);
    this._refocus(focused);
    this._tick();
  }

  // The top row stays one row. If the status, mode and fan don't fit side by side,
  // the status drops its words and keeps its icon. If they still don't fit, as
  // during a wait on a narrow card, the row wraps rather than run off the card.
  _fit() {
    const header = this.shadowRoot.querySelector(".lw-room__header");
    const status = header?.querySelector(".lw-room__status");
    const details = header?.querySelector(".lw-room__details");
    if (!status || !details) return;
    header.classList.remove("lw-room__header--tight");
    if (details.offsetTop < status.offsetTop + status.offsetHeight) return;
    header.classList.add("lw-room__header--tight");
    if (header.scrollWidth > header.clientWidth) header.classList.remove("lw-room__header--tight");
  }

  // The card is drawn afresh each time, which would drop the keyboard's place on it.
  // So before a redraw, note which button has the focus, and after it, give the focus
  // to the button that took its place.
  _focused() {
    const button = this.shadowRoot.activeElement?.closest?.("button[data-act]");
    if (!button) return null;
    const { act, kind, change, value } = button.dataset;
    return { act, kind, change, value, picking: Boolean(this.shadowRoot.querySelector(".lw-room__choices")) };
  }

  _refocus(focused) {
    if (!focused) return;
    const find = (selector) => this.shadowRoot.querySelector(selector);
    const same = ["act", "kind", "change", "value"]
      .filter((key) => focused[key] != null)
      .map((key) => `[data-${key}="${CSS.escape(focused[key])}"]`)
      .join("");
    const button =
      // Choices just opened: start on the room's own choice.
      (this._open && !focused.picking && (find(".lw-room__choice--chosen") ?? find(".lw-room__choice"))) ||
      find(`button${same}:not([disabled])`) ||
      // A choice made: back to the mode or fan button it came from.
      find(`button[data-act="open"][data-kind="${CSS.escape(focused.act)}"]`) ||
      // A target at its limit: the other step.
      (focused.act === "target" && find(".lw-room__step:not([disabled])"));
    button?.focus?.({ preventScroll: true });
  }

  // Where the band and dot are drawn on the bar now, by class: partway through a
  // slide if one is running.
  _placed() {
    const placed = {};
    for (const part of this.shadowRoot.querySelectorAll(".lw-room__range > div")) {
      const { left, width } = getComputedStyle(part);
      placed[part.className] = { left, width };
    }
    return placed;
  }

  // The card is drawn afresh each time, so the band and dot start where they were
  // drawn and the transition carries them to where they are now. A redraw partway
  // through a slide carries on from there.
  _slide(before) {
    const parts = [...this.shadowRoot.querySelectorAll(".lw-room__range > div")].filter((part) => before[part.className]);
    if (!parts.length) return;
    const now = parts.map((part) => part.style.cssText);
    parts.forEach((part) => Object.assign(part.style, before[part.className]));
    parts[0].getBoundingClientRect(); // lay out the old place first
    parts.forEach((part, i) => (part.style.cssText = now[i]));
  }

  // The top row: the room's status, then its mode and fan speed to pick from
  // and, during the wait between heating and cooling, Switch now. While mode or fan is
  // open, its choices take the row's place, so the card stays the height it was.
  _header(room) {
    const controls = this._controls(room);
    // The fan shows only while the AC is running: an AC that is off has no fan to
    // set, and still reports the speed it last ran at.
    const running = controls && room.ac.mode !== "off";
    if (!controls || (!running && this._open === "fan")) this._open = null;
    const picking = this._picking();
    const row = picking
      ? `${picking}<button class="lw-room__close" part="close" data-act="open" data-kind="${this._open}" aria-label="Close">${icon("close", "close-icon")}</button>`
      : `${this._status(room)}
          ${controls ? this._details(room, running) : ""}`;
    return `<div class="lw-room__header" part="header">${row}</div>`;
  }

  // Whether the room has a mode and fan to pick. A stopped room has one thing to
  // do, Start again, so nothing else competes with it.
  _controls(room) {
    return room.in_control && room.ac.available && room.state !== "stopped";
  }

  // The status says what is happening; the mode beside it says what the room is
  // set to, so a room in Auto whose AC is resting reads Idle. A status that only
  // repeats the mode (a room that is Off) is left out.
  // During the wait between heating and cooling it counts the wait down, and once
  // everyone has left it counts down to Away.
  _status(room) {
    const showsMode = this._controls(room);
    const wait = showsMode ? room.waiting ?? room.away_soon : null;
    if (wait) {
      const [before, after] = wait.text.split("{time}");
      return `<span class="lw-room__status lw-room__wait" part="status wait">${icon(room.waiting ? "clock-outline" : STATE_ICONS.away, "status-icon")}
        <span class="lw-room__wait-text" part="wait-text"><span class="lw-room__status-text">${esc(before)}</span><span class="lw-room__countdown" part="countdown" data-until="${esc(wait.until)}">${countdown(wait.until)}</span><span class="lw-room__status-text">${esc(after ?? "")}</span></span></span>`;
    }
    const text = room.status;
    const mode = showsMode ? this._choices("mode").find((choice) => choice.chosen) : null;
    if (mode?.name === text) return "";
    return `<span class="lw-room__status" part="status">${icon(STATE_ICONS[room.state], "status-icon")}<span class="lw-room__status-text" part="status-text">${esc(text)}</span></span>`;
  }

  // Mode and fan show what the room is set to; a tap opens the choices.
  _details(room, running) {
    const ac = room.ac;
    const mode = this._choices("mode").find((choice) => choice.chosen);
    const picker = (kind, glyph, text, label) =>
      `<button class="lw-room__detail lw-room__detail--${kind}" part="detail detail-${kind}"
        data-act="open" data-kind="${kind}" aria-label="${label}" aria-expanded="false">${icon(glyph, "detail-icon")}${esc(text)}${icon("chevron-down", "detail-arrow")}</button>`;
    const fans = this._choices("fan");
    // The fan shows the room's choice: the speed someone picked, or Auto with the
    // speed Local Warming has the AC on.
    const chosen = fans.find((choice) => choice.chosen);
    const fan =
      chosen && chosen.value !== "auto"
        ? chosen.name
        : `${chosen?.name ?? "Auto"}${ac.fan ? ` · ${ac.fan}` : ""}`;
    return `<div class="lw-room__details" part="details">
        ${picker("mode", MODE_ICONS[mode?.value ?? ac.mode] ?? "thermostat", mode?.name ?? ac.mode_name, "Change mode")}
        ${!running ? "" : fans.length > 1 ? picker("fan", "fan", fan, "Change fan speed") : ac.fan ? `<span class="lw-room__detail lw-room__detail--fan" part="detail detail-fan">${icon("fan", "detail-icon")}${esc(ac.fan)}</span>` : ""}
        ${room.waiting && room.switch_now_entity ? this._action("switch-now", "swap-horizontal", "Switch now") : ""}
      </div>`;
  }

  _body(room) {
    return `
      <div class="lw-room__readout" part="readout">
        <span class="lw-room__feels-like" part="feels-like">${esc(room.feels_like ?? "–")}</span>
        ${room.humidity ? `<span class="lw-room__detail lw-room__detail--humidity" part="detail detail-humidity">${icon("water-percent", "detail-icon")}${esc(room.humidity)}</span>` : ""}
        ${this._target(room)}
      </div>
      ${this._range(room)}
      ${this._reason(room)}`;
  }

  // What the room's thermostat can be set to, for "mode" or "fan", and what it is set to now.
  _choices(kind) {
    const thermostat = this._hass?.states[this._room.thermostat_entity];
    if (!thermostat) return [];
    const mode = kind === "mode";
    const chosen = mode ? thermostat.state : thermostat.attributes.fan_mode;
    const name = (value) =>
      (mode
        ? this._hass.formatEntityState?.(thermostat, value)
        : this._hass.formatEntityAttributeValue?.(thermostat, "fan_mode", value)) ?? words(value);
    return ((mode ? thermostat.attributes.hvac_modes : thermostat.attributes.fan_modes) ?? []).map((value) => ({
      value, name: name(value), chosen: value === chosen, glyph: mode ? MODE_ICONS[value] : null,
    }));
  }

  // The choices for whichever of mode and fan is open, with the room's own choice marked.
  _picking() {
    const kind = this._open;
    const choices = kind ? this._choices(kind) : [];
    if (!choices.length) return "";
    return `<div class="lw-room__choices lw-room__choices--${kind}" part="choices choices-${kind}" role="group" aria-label="${kind === "mode" ? "Mode" : "Fan speed"}">
        ${choices
          .map(
            (choice) => `<button class="lw-room__choice${choice.chosen ? " lw-room__choice--chosen" : ""}" part="choice${choice.chosen ? " choice-chosen" : ""}"
          data-act="${kind}" data-value="${esc(choice.value)}" aria-pressed="${choice.chosen}">${choice.glyph ? icon(choice.glyph, "choice-icon") : ""}${esc(choice.name)}</button>`,
          )
          .join("")}
      </div>`;
  }

  // The target with a button either side. Steps and limits are the thermostat's own.
  _target(room) {
    const thermostat = this._hass?.states[room.thermostat_entity]?.attributes;
    const value = thermostat?.temperature;
    const step = (direction, change, glyph, label, disabled) =>
      `<button class="lw-room__step lw-room__step--${direction}" part="step step-${direction}" data-act="target" data-change="${change}"
        aria-label="${label}" ${disabled ? "disabled" : ""}>${icon(glyph, "step-icon")}</button>`;
    return `<div class="lw-room__target" part="target">
        ${step("down", -1, "minus", "Cooler", value == null || value <= thermostat.min_temp)}
        <span class="lw-room__target-value" part="target-value">${esc(room.target ?? "–")}</span>
        ${step("up", 1, "plus", "Warmer", value == null || value >= thermostat.max_temp)}
      </div>`;
  }

  // Where it feels like now, against the comfortable range around the target.
  _range(room) {
    const scale = room.scale;
    if (!scale) return "";
    return `<div class="lw-room__range" part="range" role="img" aria-label="Feels like ${esc(room.feels_like)}, target ${esc(room.target)}">
        <div class="lw-room__range-band" part="range-band" style="left:${scale.from}%;width:${scale.to - scale.from}%"></div>
        <div class="lw-room__range-dot" part="range-dot" style="left:${scale.feels_like}%"></div>
      </div>`;
  }

  // Why the AC is doing what it is, for a room running in Auto.
  _reason(room) {
    return room.reason ? `<div class="lw-room__reason" part="reason">${esc(room.reason)}</div>` : "";
  }

  _action(kind, glyph, label) {
    return `<button class="lw-room__action lw-room__action--${kind}" part="action action-${kind}" data-act="${kind}">${icon(glyph, "action-icon")}${label}</button>`;
  }

  // After a safety stop: what happened, and the one way on.
  _stopped(room) {
    return `<div class="lw-room__stopped" part="stopped">
        <span class="lw-room__stopped-text" part="stopped-text">The AC was being changed too often, so Local Warming turned it off and stopped.</span>
        ${room.resume_entity ? this._action("start-again", "play", "Start again") : ""}</div>`;
  }

  _offline() {
    return `<div class="lw-room__offline" part="offline">${icon("wifi-off", "offline-icon")}
        <span>The AC isn't responding.<br>Local Warming carries on when it's back.</span></div>`;
  }

  // No temperature reading for 10 minutes: why the AC is off, and what comes next.
  _noReading() {
    return `<div class="lw-room__offline" part="offline">${icon("thermometer-off", "offline-icon")}
        <span>No temperature reading, so the AC is off.<br>Local Warming carries on when a sensor is back.</span></div>`;
  }

  // Counts the wait down, only while one is showing.
  _tick() {
    const clock = this.shadowRoot.querySelector(".lw-room__countdown");
    if (clock && !this._ticking && this.isConnected) {
      this._ticking = setInterval(() => {
        const shown = this.shadowRoot.querySelector(".lw-room__countdown");
        if (shown) shown.textContent = countdown(shown.dataset.until);
      }, 1000);
    } else if (!clock && this._ticking) {
      clearInterval(this._ticking);
      this._ticking = null;
    }
  }

  // --- Clicks ---

  _click(event) {
    const button = event.target.closest("button[data-act]");
    if (!button) {
      // Anywhere else on the card opens the room's thermostat, on a dashboard and
      // in the panel alike.
      if (this._room?.thermostat_entity)
        this._fire("hass-more-info", { entityId: this._room.thermostat_entity });
      return;
    }
    event.stopPropagation(); // a button isn't a tap on the card
    const room = this._room;
    const thermostat = room.thermostat_entity;
    switch (button.dataset.act) {
      case "target": {
        const { temperature, target_temp_step: step = 0.5, min_temp, max_temp } = this._hass.states[thermostat].attributes;
        const next = Math.round((temperature + Number(button.dataset.change) * step) / step) * step;
        return this._call(button, "climate", "set_temperature", {
          entity_id: thermostat,
          temperature: Math.min(max_temp, Math.max(min_temp, next)),
        });
      }
      case "open":
        this._open = this._open === button.dataset.kind ? null : button.dataset.kind;
        return this._render();
      // Auto hands the whole room back to Local Warming, fan included.
      case "mode":
        return this._choose(button, "set_hvac_mode", { entity_id: thermostat, hvac_mode: button.dataset.value });
      case "fan":
        return this._choose(button, "set_fan_mode", { entity_id: thermostat, fan_mode: button.dataset.value });
      case "switch-now":
        return this._call(button, "button", "press", { entity_id: room.switch_now_entity });
      case "start-again":
        return this._call(button, "button", "press", { entity_id: room.resume_entity });
    }
  }

  // A choice made: send it, then close the choices.
  async _choose(button, service, data) {
    await this._call(button, "climate", service, data);
    this._open = null;
    this._render();
  }

  async _call(button, domain, service, data) {
    button.disabled = true;
    try {
      await this._hass.callService(domain, service, data);
    } catch (err) {
      this._fire("hass-notification", { message: err.message });
    } finally {
      button.disabled = false;
    }
  }

  _fire(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }
}

// The panel shares these.
export { DOMAIN, esc };

// The panel loads this file too; whichever comes first defines the card.
if (!customElements.get(CARD)) {
  customElements.define(CARD, LocalWarmingRoomCard);
  window.customCards = window.customCards ?? [];
  window.customCards.push({
    type: CARD,
    name: "Local Warming room",
    description: "What a room feels like, its target and what the AC is doing.",
    preview: true,
    documentationURL: "https://github.com/lebronaire/local-warming",
  });
}
