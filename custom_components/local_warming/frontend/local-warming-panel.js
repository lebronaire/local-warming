// The Local Warming panel.
// Displays and sends only: checks, units and words come from the websocket commands.
// No build step. Uses Home Assistant's theme, icons and entity pickers.

const BASE = "/local-warming";
const STATIC = "/local_warming_panel";
const LOGO = "Local Warming"; // the main page's title: shown as the logo
const VERSION = new URL(import.meta.url).search; // ?v=…, so a new logo loads afresh too

// Each room on the main page is the same card people add to their dashboards.
const { DOMAIN, esc } = await import(`./local-warming-room-card.js${VERSION}`);
const { CHART_STYLE, SPANS, drawChart } = await import(`./local-warming-chart.js${VERSION}`);
// A chart on screen is read again once it is this old, when the room next says something.
const CHART_FRESH = 5 * 60 * 1000;

const ago = (iso) => {
  if (!iso) return "";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(iso).toLocaleDateString();
};

const icon = (name) => `<ha-icon icon="mdi:${name}"></ha-icon>`;

// How many decimal places a setting's step has, to show and step its value by.
const decimals = (setting) => (String(setting.step).split(".")[1] ?? "").length;

// Home Assistant loads its entity pickers on demand; opening a card editor loads them.
let pickersLoaded;
const loadPickers = () => {
  pickersLoaded ??= (async () => {
    if (customElements.get("ha-selector")) return;
    const helpers = await window.loadCardHelpers();
    const card = await helpers.createCardElement({ type: "entities", entities: [] });
    await card.constructor.getConfigElement();
    await customElements.whenDefined("ha-selector");
  })();
  return pickersLoaded;
};

// A ? beside a heading on a room's Overview, opening the explanation with that id.
const helpButton = (id, name) =>
  `<button class="help" popovertarget="${id}" aria-label="${name}" title="${name}">${icon("help-circle-outline")}</button>`;

// What a room's Overview headings mean, in plain words. Drawn once with the page, apart
// from the sections a status update redraws, so one stays open to read.
const HELP = `
  <div class="helptip" id="help-feels" popover>
    <h3>Feels like</h3>
    <p>Feels like is how warm the room feels to a person, not just what a thermometer reads.</p>
    <p>Local Warming works it out from the air temperature, the humidity, the air the AC's fan moves and the weather lately. Damp air feels warmer. Moving air feels cooler. After warm weeks people get used to warmth, so a room feels cooler; after cold weeks, warmer.</p>
    <p>Local Warming runs the AC to keep this number at the target.</p>
    <button class="btn quiet" popovertarget="help-feels" popovertargetaction="hide">Close</button>
  </div>
  <div class="helptip" id="help-events" popover>
    <h3>Events</h3>
    <p>Events are changes to how this room is set: a new target, a different mode or fan speed, everyone leaving or coming home, or Local Warming being turned off or on.</p>
    <p>Each one says who made it: someone in Home Assistant, someone using the AC's own remote, an automation, or Local Warming itself.</p>
    <p>View more shows the whole history, with what the room, the weather and the AC were doing at each change.</p>
    <button class="btn quiet" popovertarget="help-events" popovertargetaction="hide">Close</button>
  </div>`;

const STYLE = `
  :host {
    display: block; min-height: 100%; background: var(--primary-background-color);
    color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, sans-serif);
    --lw-muted: var(--secondary-text-color);
    --lw-line: var(--divider-color);
    --lw-raised: color-mix(in srgb, var(--primary-text-color) 7%, transparent);
    --lw-radius: var(--ha-card-border-radius, 12px);
  }
  * { box-sizing: border-box; }
  button { font: inherit; color: inherit; }
  ha-icon { --mdc-icon-size: 20px; flex: none; }
  .toolbar { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 4px;
    height: var(--header-height, 56px);
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, var(--text-primary-color)); }
  .toolbar h1 { flex: 1; margin: 0 8px; font-size: 20px; font-weight: 400; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .iconbtn { width: 44px; height: 44px; border: 0; background: none; border-radius: 50%; cursor: pointer;
    display: flex; align-items: center; justify-content: center; color: inherit; }
  .iconbtn:hover { background: color-mix(in srgb, currentColor 10%, transparent); }
  .iconbtn ha-icon { --mdc-icon-size: 24px; }
  /* Every page fills the width beside Home Assistant's sidebar, from its edge. The title,
     tabs, content and Save line up in one column at the left. */
  .column { width: 100%; padding: 0 16px; display: flex; align-items: center; gap: 8px; }
  .toolbar .column h1 { margin: 0; }
  .toolbar h1 img { display: block; height: 40px; } /* as tall as the buttons */
  .toolbar .start { position: absolute; top: 0; left: 4px; height: 100%; display: flex; align-items: center; }
  .toolbar.with-menu .column { padding-left: 60px; }
  .toolbar .end { position: absolute; top: 0; right: 8px; height: 100%; display: flex; align-items: center; gap: 4px; }
  @media (max-width: 960px) { .toolbar .column { padding-right: 112px; } }
  /* A room's name, or Add a room, between the logo and the tabs. */
  .heading .column { padding-top: 16px; flex-wrap: wrap; column-gap: 20px; }
  .heading h2 { margin: 0; font-size: 22px; font-weight: 400; }
  /* A room's Local Warming switch, beside its name: it governs the whole room. */
  .heading .control { display: flex; align-items: center; gap: 8px; font-size: 14px; color: var(--lw-muted); }
  .heading .control:empty { display: none; }
  /* Tabs under the toolbar: Rooms and Settings on the main pages, Overview and Settings
     on a room's page. */
  .tabs { border-bottom: 1px solid var(--lw-line); }
  .tabs .column { align-items: stretch; gap: 20px; height: 48px; }
  .tab { border: 0; background: none; cursor: pointer; padding: 2px 4px 0; font-size: 15px; font-weight: 500;
    color: var(--lw-muted); border-bottom: 2px solid transparent; }
  .tab:hover { color: var(--primary-text-color); }
  .tab[aria-current] { color: var(--primary-text-color); border-bottom-color: var(--primary-color); }
  .footer { position: sticky; bottom: 0; z-index: 2; padding: 12px 0 calc(12px + env(safe-area-inset-bottom));
    background: var(--primary-background-color); border-top: 1px solid var(--lw-line); }
  .footer .column { justify-content: flex-end; }
  .page { padding: 16px 16px 48px; display: flex; flex-direction: column; gap: 20px; }
  /* Settings pages keep a readable width at the left, Save included. */
  .page.narrow > * { max-width: 608px; }
  .footer .column::after { content: ""; width: max(0px, 100% - 608px); }
  /* A room's Overview: the card and why it feels that way, then the AC and events,
     side by side where they fit; any banner across both. */
  .page.overview { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; align-items: start; }
  .overview > .banner-slot { grid-column: 1 / -1; }
  .overview > .banner-slot:empty { display: none; }
  .overview > .chart-slot { grid-column: 1 / -1; min-width: 0; }
  .overview .left, .overview .right { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .banner { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; border-radius: 12px; padding: 12px 16px; font-size: 14px;
    background: color-mix(in srgb, var(--warning-color, #ffa600) 15%, transparent); }
  .banner p { margin: 0; flex: 1; min-width: 200px; }
  .row-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .label { margin: 0 4px; font-size: 13px; font-weight: 500; color: var(--lw-muted); letter-spacing: .04em; text-transform: uppercase; }
  .hint { margin: 0 4px; font-size: 13px; color: var(--lw-muted); line-height: 1.4; }
  .hint a { color: var(--primary-color); }
  .btn { border: 0; border-radius: 999px; padding: 0 18px; min-height: 40px; cursor: pointer; font-size: 14px; font-weight: 500;
    display: inline-flex; align-items: center; justify-content: center; gap: 6px; white-space: nowrap; }
  .btn.primary { background: var(--primary-color); color: var(--text-primary-color); }
  .btn.quiet { background: var(--lw-raised); }
  .btn.danger { background: none; color: var(--error-color); }
  .btn[disabled] { opacity: .5; cursor: default; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); gap: 16px; align-items: start; }
  ha-card { display: block; }
  .caption { font-size: 13px; color: var(--lw-muted); }
  .card { padding: 18px; display: flex; flex-direction: column; gap: 14px; }
  /* A room on the Rooms tab: its name and the way to its page, then its card. */
  .room { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .room-head { display: flex; align-items: center; gap: 8px; padding-left: 4px; }
  .room-head .name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .room-head .iconbtn { flex: none; color: var(--lw-muted); }
  .name { margin: 0; font-size: 17px; font-weight: 500; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chips .adding { flex-basis: 100%; }
  .tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .tile { background: var(--lw-raised); border-radius: 12px; padding: 12px; display: flex; flex-direction: column; gap: 6px; }
  .tile .k { font-size: 13px; color: var(--lw-muted); display: flex; align-items: center; gap: 6px; }
  .tile .k ha-icon { --mdc-icon-size: 15px; }
  .tile .v { font-size: 20px; }
  .tile .e { font-size: 13px; color: var(--lw-muted); }
  /* The ? beside a heading or a setting, and the explanation it opens in the middle of the screen. */
  .help { border: 0; background: none; padding: 2px; margin: 0; cursor: pointer; color: var(--lw-muted); vertical-align: middle; line-height: 0; display: inline-flex; }
  .help ha-icon { --mdc-icon-size: 18px; }
  .help:hover, .help:focus-visible { color: var(--primary-color); }
  .helptip { width: min(420px, calc(100vw - 32px)); box-sizing: border-box; border: 0; border-radius: var(--lw-radius); padding: 20px 24px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color); box-shadow: 0 8px 28px rgba(0, 0, 0, .3); }
  .helptip::backdrop { background: rgba(0, 0, 0, .32); }
  .helptip h3 { margin: 0 0 10px; font-size: 18px; font-weight: 500; }
  .helptip p { margin: 0 0 10px; font-size: 14px; line-height: 1.5; }
  .helptip .btn { margin-top: 6px; }
  .events { display: flex; flex-direction: column; }
  .event, a.device { display: flex; align-items: center; gap: 12px; min-height: 52px; }
  .event .what, a.device .what { flex: 1; display: flex; flex-direction: column; gap: 2px; }
  .event .what span:last-child, a.device .what span:last-child { font-size: 13px; color: var(--lw-muted); }
  .event time { font-size: 13px; color: var(--lw-muted); white-space: nowrap; }
  a.device { color: inherit; text-decoration: none; border-radius: 10px; margin: 0 -8px; padding: 0 8px; }
  a.device:hover { background: var(--lw-raised); }
  a.device > ha-icon { color: var(--lw-muted); }
  .devices .info { margin: 0 4px 0 56px; font-size: 14px; color: var(--lw-muted); line-height: 1.6; }
  /* View more under a room's last events: a text link, in Home Assistant's orange. */
  .link { align-self: center; margin-top: 8px; padding: 6px 8px; font-size: 14px; font-weight: 500;
    color: var(--orange-color, #ff9800); text-decoration: none; }
  .link:hover, .link:focus-visible { text-decoration: underline; }
  /* The Events tab: a table of every change, a row for each day above its changes,
     and Show older at the end. Wider than the page, it scrolls sideways. */
  .table { overflow-x: auto; }
  table.changes { width: 100%; border-collapse: collapse; font-size: 14px; }
  .changes th, .changes td { padding: 8px 12px; text-align: left; vertical-align: top; white-space: nowrap; border-bottom: 1px solid var(--lw-line); }
  .changes thead th { font-size: 12px; font-weight: 500; color: var(--lw-muted); letter-spacing: .04em; text-transform: uppercase; }
  .changes tr.day th { padding-top: 18px; font-size: 13px; font-weight: 500; color: var(--lw-muted); }
  .changes td.what { white-space: normal; min-width: 220px; }
  .changes .what > div { display: flex; align-items: flex-start; gap: 10px; }
  .changes .ico { width: 28px; height: 28px; border-radius: 8px; flex: none; }
  .changes .ico ha-icon { --mdc-icon-size: 16px; }
  .changes small { display: block; color: var(--lw-muted); font-size: 12px; }
  .changes .none { color: var(--lw-muted); }
  .older { display: flex; justify-content: center; padding: 12px; }
  .ico { width: 36px; height: 36px; border-radius: 10px; background: var(--lw-raised); display: flex; align-items: center; justify-content: center; }
  /* Settings */
  .group { display: flex; flex-direction: column; gap: 8px; }
  .list { background: var(--card-background-color); border: 1px solid var(--lw-line); border-radius: 16px; overflow: hidden; }
  .item { display: flex; align-items: center; gap: 12px; min-height: 52px; padding: 0 16px; border-top: 1px solid var(--lw-line); font-size: 15px; }
  .item:first-child { border-top: 0; }
  .item.tap { cursor: pointer; }
  .item.tap:hover { background: var(--lw-raised); }
  .item.open { flex-wrap: wrap; padding-top: 12px; padding-bottom: 14px; background: var(--lw-raised); }
  .item.block { flex-direction: column; align-items: stretch; gap: 10px; padding-top: 14px; padding-bottom: 14px; }
  .item .val { margin-left: auto; color: var(--lw-muted); display: flex; align-items: center; gap: 8px; text-align: right; }
  .item .val.custom { color: var(--primary-text-color); }
  .item.dim { color: var(--lw-muted); }
  .tag { font-size: 12px; color: var(--lw-muted); background: var(--lw-raised); border-radius: 6px; padding: 2px 7px; white-space: nowrap; }
  .mark { width: 8px; height: 8px; border-radius: 50%; background: var(--primary-color); flex: none; }
  .reset { width: 32px; height: 32px; border: 0; background: none; color: var(--primary-color); cursor: pointer; border-radius: 50%; display: flex; align-items: center; justify-content: center; }
  .item.number { padding-top: 8px; padding-bottom: 8px; }
  .item .what { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .item .what small { font-size: 12px; color: var(--lw-muted); line-height: 1.35; }
  .mini { display: flex; align-items: center; gap: 4px; flex: none; }
  .pair .row-head { display: flex; align-items: flex-start; gap: 8px; }
  .pair .label-line { display: inline-flex; align-items: center; gap: 2px; }
  .pair .range { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 8px; }
  .pair .to { color: var(--lw-muted); }
  dialog.more { max-width: min(440px, 90vw); border: none; border-radius: var(--ha-card-border-radius, 12px); padding: 20px 24px; background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121); box-shadow: 0 8px 32px rgba(0,0,0,.35); }
  dialog.more::backdrop { background: rgba(0,0,0,.4); }
  dialog.more h2 { margin: 0 0 8px; font-size: 18px; font-weight: 500; }
  dialog.more p { margin: 0 0 10px; line-height: 1.45; }
  dialog.more .actions { display: flex; justify-content: flex-end; margin-top: 12px; }
  .mini .num { min-width: 64px; text-align: center; font-size: 15px; color: var(--lw-muted); }
  .mini .num.own { color: var(--primary-text-color); }
  .step { width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--lw-line); background: var(--card-background-color); cursor: pointer;
    display: flex; align-items: center; justify-content: center; }
  .step ha-icon { --mdc-icon-size: 18px; }
  .segmented { display: grid; grid-auto-columns: minmax(0, 1fr); grid-auto-flow: column; background: var(--lw-raised); border-radius: 10px; padding: 3px; }
  .segmented button { border: 0; background: none; color: var(--lw-muted); border-radius: 8px; min-height: 40px; cursor: pointer; font-size: 14px; }
  .segmented button[aria-checked="true"] { background: var(--card-background-color); color: var(--primary-text-color); box-shadow: 0 1px 2px rgba(0,0,0,.2); }
  .textfield { margin-left: auto; text-align: right; background: none; border: 0; font: inherit; color: var(--primary-text-color); width: 60%; min-height: 44px; outline: none; }
  .picker { padding: 8px 12px 12px; }
  .sensors { padding: 14px 16px; display: flex; flex-direction: column; gap: 16px; }
  .sensors > div { display: flex; flex-direction: column; gap: 8px; }
  .sensor { display: inline-flex; align-items: center; gap: 8px; background: var(--lw-raised); border-radius: 10px; padding: 6px 6px 6px 12px; font-size: 14px; }
  .sensor b { font-weight: 500; }
  .sensor button { width: 28px; height: 28px; border: 0; background: none; color: var(--lw-muted); cursor: pointer; border-radius: 50%; display: flex; align-items: center; justify-content: center; }
  .add { display: inline-flex; align-items: center; gap: 4px; border: 1px dashed var(--lw-line); background: none; color: var(--primary-color);
    border-radius: 10px; padding: 0 12px; min-height: 40px; cursor: pointer; font-size: 14px; }
  .bars { display: flex; align-items: flex-end; gap: 3px; height: 20px; flex: none; }
  .bars i { display: block; width: 6px; border-radius: 2px; background: var(--lw-raised); }
  .bars i.on { background: var(--primary-color); }
  .item.dim .bars i.on { background: color-mix(in srgb, var(--primary-color) 35%, transparent); }
  select { margin-left: auto; font: inherit; font-size: 15px; color: var(--primary-text-color); background: var(--lw-raised); border: 0;
    border-radius: 8px; padding: 8px 10px; min-height: 40px; max-width: 55%; }
  .error { background: color-mix(in srgb, var(--error-color) 15%, transparent); color: var(--primary-text-color); border-radius: 12px; padding: 12px 14px; font-size: 14px; }
  .remove { align-self: center; }
  .empty { padding: 24px; text-align: center; color: var(--lw-muted); }
  @media (max-width: 600px) { .page { padding: 12px 12px 40px; } .column { padding: 0 12px; } .footer .btn { flex: 1; } }
`;

class LocalWarmingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._path = "";
    this._status = null;
    this._config = null;
    this._edit = null;
    this.shadowRoot.addEventListener("click", (event) => this._click(event));
    // On a page refresh Home Assistant can make the element and hand it these before
    // this file has finished loading (it waits for the room card first). They then sit
    // on the element as plain values and hide the setters, and the page stays blank.
    // Hand them to the setters now, hass last since it starts the page.
    for (const name of ["route", "narrow", "hass"]) {
      if (!Object.hasOwn(this, name)) continue;
      const value = this[name];
      delete this[name];
      this[name] = value;
    }
  }

  // --- Home Assistant hands the panel these ---

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    for (const picker of this.shadowRoot.querySelectorAll("ha-selector, local-warming-room-card")) picker.hass = hass;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
    const logo = this.shadowRoot.querySelector("h1 img");
    if (logo && logo.getAttribute("src") !== this._logo()) logo.src = this._logo();
    if (first) {
      this._subscribe();
      this._show();
    }
  }

  _logo() {
    return `${STATIC}/${this._hass?.themes?.darkMode ? "dark_logo" : "logo"}.svg${VERSION}`;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = narrow;
    this.shadowRoot.querySelector(".toolbar")?.classList.toggle("with-menu", !!menu && narrow);
  }

  set route(route) {
    const path = route?.path ?? "";
    if (path === this._path && this._rendered) return;
    this._path = path;
    if (this._hass) this._show();
  }

  connectedCallback() {
    if (this._hass && !this._unsubscribe) this._subscribe();
  }

  disconnectedCallback() {
    this._unsubscribe?.then((unsubscribe) => unsubscribe());
    this._unsubscribe = null;
  }

  _subscribe() {
    this._unsubscribe = this._hass.connection.subscribeMessage(
      (status) => {
        this._status = status;
        if (this._view().live) this._render();
        this._showControl();
      },
      { type: `${DOMAIN}/subscribe_status` },
    );
  }

  _send(type, fields = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, ...fields });
  }

  _go(path) {
    this._open(`${BASE}${path}`);
  }

  // Any page of Home Assistant's, opened in place.
  _open(url) {
    history.pushState(null, "", url);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _room(roomId) {
    return this._status?.rooms.find((room) => room.room_id === roomId);
  }

  // A room's page before its status is in, or once the room is gone.
  _noRoom() {
    this._frame("Room", "room", `<div class="page narrow"><p class="caption">${this._status ? "This room has been removed." : "Loading…"}</p></div>`);
  }

  // Which page the address shows.
  _view() {
    const parts = this._path.split("/").filter(Boolean);
    if (parts[0] === "room" && parts[2] === "settings") return { name: "settings", roomId: parts[1] };
    if (parts[0] === "room" && parts[2] === "events") return { name: "events", roomId: parts[1], live: true };
    if (parts[0] === "room") return { name: "room", roomId: parts[1], live: true };
    if (parts[0] === "new") return { name: "settings" };
    if (parts[0] === "house") return { name: "house" };
    return { name: "home", live: true };
  }

  async _show() {
    this._rendered = true;
    const view = this._view();
    this._edit = null;
    this._error = null;
    if (view.live) {
      this._render();
      return;
    }
    // A room's Settings tab is titled with its name, known from its status until its settings load.
    const [title, nav] =
      view.name === "house" ? [LOGO, "menu"]
      : view.roomId ? [this._room(view.roomId)?.name ?? "Room", "room"]
      : ["Add a room", "close"];
    this._frame(title, nav, `<div class="page narrow"><p class="caption">Loading…</p></div>`);
    try {
      [this._config] = await Promise.all([this._send("get_config"), loadPickers()]);
    } catch (err) {
      this._frame(title, nav, `<div class="page narrow"><div class="error">${esc(err.message)}</div></div>`);
      return;
    }
    if (view.name === "house") this._startHouse();
    else this._startRoom(view.roomId);
  }

  _render() {
    const view = this._view();
    if (view.name === "home") this._renderHome();
    else if (view.name === "room") this._renderRoom(view.roomId);
    else if (view.name === "events") this._renderEvents(view.roomId);
    else this._renderEdit();
  }

  // The toolbar and page, the same on every page: the logo, any title under it, the
  // tabs and the content line up at the left. nav: "menu" (the main pages, with Rooms
  // and Settings tabs, and Home Assistant's menu button when the sidebar is hidden),
  // "room" (a room's page, titled with its name, with Overview, Events and Settings
  // tabs) or "close" (Add a room). A room's page and Add a room have a close button in
  // the top right, back to all rooms. A settings page's Save sits in a footer that
  // stays on screen.
  _frame(title, nav, body, save = "") {
    const main = nav === "menu";
    const view = this._view();
    const id = view.roomId ? ` data-id="${esc(view.roomId)}"` : "";
    const tab = (act, name) =>
      `<button class="tab" data-act="${act}"${id}${act === view.name ? ' aria-current="page"' : ""}>${name}</button>`;
    const tabs = main
      ? tab("home", "Rooms") + tab("house", "Settings")
      : nav === "room" ? tab("room", "Overview") + tab("events", "Events") + tab("settings", "Settings") : "";
    const close = main
      ? ""
      : `<button class="iconbtn" data-act="home" aria-label="${nav === "room" ? "Back to all rooms" : "Close without saving"}">${icon("close")}</button>`;
    this.shadowRoot.innerHTML = `<style>${STYLE}${CHART_STYLE}</style>
      <div class="toolbar ${main && this._narrow ? "with-menu" : ""}">
        ${main ? `<div class="start"><ha-menu-button></ha-menu-button></div>` : ""}
        <div class="column"><h1><img src="${this._logo()}" alt="${LOGO}"></h1></div>
        <div class="end">${close}</div></div>
      ${main ? "" : `<div class="heading"><div class="column">${nav === "room" ? `<div class="control"></div>` : ""}<h2>${esc(title)}</h2></div></div>`}
      ${tabs ? `<nav class="tabs" aria-label="${esc(main ? LOGO : title)}"><div class="column">${tabs}</div></nav>` : ""}
      ${body}${save ? `<div class="footer"><div class="column">${save}</div></div>` : ""}`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    this._showControl();
  }

  // A room's Local Warming switch, before its name on every tab so it stays put
  // whatever the name, in step with its status. After a tap it shows what was asked
  // until the status agrees, so a status from before the change doesn't flip it back.
  _showControl() {
    const slot = this.shadowRoot.querySelector(".heading .control");
    if (!slot) return;
    const room = this._room(this._view().roomId);
    if (!room?.control_entity) {
      slot.replaceChildren();
      return;
    }
    let toggle = slot.querySelector("ha-switch");
    if (toggle?.dataset.control !== room.control_entity) {
      slot.innerHTML = `<ha-switch data-control="${esc(room.control_entity)}" aria-label="Use Local Warming in ${esc(room.name)}"></ha-switch>`;
      toggle = slot.querySelector("ha-switch");
      toggle.addEventListener("change", () => this._turnControl(toggle.checked));
    }
    if (toggle.dataset.want && toggle.dataset.want !== String(room.in_control)) return;
    delete toggle.dataset.want;
    toggle.disabled = false;
    toggle.checked = room.in_control;
  }

  // Turn Local Warming on or off in the room shown, from its switch or the banner's Turn on.
  _turnControl(on) {
    const toggle = this.shadowRoot.querySelector(".heading ha-switch[data-control]");
    toggle.checked = on;
    toggle.disabled = true;
    toggle.dataset.want = String(on);
    this._hass.callService("switch", on ? "turn_on" : "turn_off", { entity_id: toggle.dataset.control }).catch((err) => {
      delete toggle.dataset.want;
      toggle.disabled = false;
      toggle.checked = !on;
      alert(err.message);
    });
  }

  // --- Clicks ---

  _click(event) {
    const target = event.target.closest("[data-act]");
    if (!target) return;
    if (target.tagName === "A") event.preventDefault(); // a link opens its page here, without a reload
    const { act, id, key, value } = target.dataset;
    event.stopPropagation();
    switch (act) {
      case "home":
        return this._go("");
      case "room":
        return this._go(`/room/${id}`);
      case "settings":
        return this._go(`/room/${id}/settings`);
      case "events":
        return this._go(`/room/${id}/events`);
      case "older":
        return this._loadEvents(id, true);
      case "control_on":
        return this._turnControl(true);
      case "chart-span":
        return this._loadChart(this._view().roomId, Number(value));
      case "chart-line":
        return this._toggleChartLine(key);
      case "device":
        return this._open(target.getAttribute("href"));
      case "house":
        return this._go("/house");
      case "add":
        return this._go("/new");
      default:
        return this._editAct(act, target, key, value);
    }
  }

  // --- What Local Warming is doing: every room ---

  _renderHome() {
    const status = this._status;
    // The same rooms as already shown: update their cards in place, so a card can
    // finish what it is showing, such as the dot sliding to a new target.
    // A renamed room counts as a different one, so its title row is drawn again.
    const shown = [...this.shadowRoot.querySelectorAll(".grid local-warming-room-card")].map((card) => card.dataset.id + card.dataset.name);
    if (status?.running && shown.length && shown.join() === status.rooms.map((room) => room.room_id + room.name).join()) {
      this._fillRoomCards();
      return;
    }
    let body;
    if (!status) body = `<p class="caption">Loading…</p>`;
    else if (!status.running) body = `<ha-card><div class="empty">Local Warming isn't running right now. You'll find it under Settings › Devices &amp; services.</div></ha-card>`;
    else
      body = `
        <div class="row-head">
          <p class="hint">Every room Local Warming looks after. Tap a room's cog to see what it's doing and why.</p>
          <button class="btn primary" data-act="add">${icon("plus")}Add room</button>
        </div>
        ${status.rooms.length
          ? `<div class="grid">${status.rooms.map((room) => this._roomCard(room)).join("")}</div>`
          : `<ha-card><div class="empty">No rooms yet. Add one and Local Warming starts looking after it.</div></ha-card>`}`;
    this._frame(LOGO, "menu", `<div class="page">${body}</div>`);
    this._fillRoomCards();
  }

  // A room on the main page: a title row with the room's name and a cog that opens
  // its page, then the room card, which works as it does on a dashboard.
  _roomCard(room) {
    const id = esc(room.room_id);
    const name = esc(room.name);
    return `<section class="room">
        <div class="room-head"><h2 class="name">${name}</h2>
          <button class="iconbtn" data-act="room" data-id="${id}" aria-label="Open ${name}" title="Open ${name}">${icon("cog")}</button></div>
        <local-warming-room-card data-id="${id}" data-name="${name}"></local-warming-room-card>
      </section>`;
  }

  _fillRoomCards() {
    for (const card of this.shadowRoot.querySelectorAll("local-warming-room-card")) {
      card.hass = this._hass;
      card.room = this._room(card.dataset.id);
    }
  }

  // --- What Local Warming is doing: one room ---

  // A room's Overview tab: its room card, as on the Rooms tab, then what it is telling
  // the AC and why, its Events and its Log. The same room as already shown keeps its
  // card and has the rest drawn again around it, so the card can finish what it is
  // showing (choices open, the dot sliding) as it does on the Rooms tab.
  _renderRoom(roomId) {
    const room = this._room(roomId);
    if (!room) return this._noRoom();
    const sections = this._roomSections(room);
    const card = this.shadowRoot.querySelector(".overview local-warming-room-card");
    if (card?.dataset.id === room.room_id && card.dataset.name === room.name) {
      const page = card.closest(".overview");
      page.querySelector(".banner-slot").innerHTML = sections.banner;
      page.querySelector(".why-slot").innerHTML = sections.why;
      page.querySelector(".right").innerHTML = sections.right;
    } else {
      this._frame(
        room.name,
        "room",
        `<div class="page overview">
          <div class="banner-slot">${sections.banner}</div>
          <div class="chart-slot"></div>
          <div class="left">
            <local-warming-room-card data-id="${esc(room.room_id)}" data-name="${esc(room.name)}"></local-warming-room-card>
            <div class="why-slot">${sections.why}</div>
          </div>
          <div class="right">${sections.right}</div>
          ${HELP}
        </div>`,
      );
      this._drawChart();
    }
    this._fillRoomCards();
    this._freshenChart(room.room_id);
  }

  // --- A room's history chart, under its Overview ---

  // Read the chart when there is none for this room, or the one shown has gone stale.
  _freshenChart(roomId) {
    const chart = this._chart;
    if (chart?.roomId === roomId && (chart.asking || Date.now() - chart.at < CHART_FRESH)) return;
    this._loadChart(roomId, chart?.roomId === roomId ? chart.hours : SPANS[0][0]);
  }

  async _loadChart(roomId, hours) {
    const shown = this._chart?.roomId === roomId ? this._chart : null;
    const asking = { roomId, hours, data: shown?.data, at: Date.now(), asking: true };
    this._chart = asking;
    this._drawChart();
    try {
      const data = await this._send("room_chart", { room_id: roomId, hours });
      if (this._chart !== asking) return; // a newer request took its place
      this._chart = { roomId, hours, data, at: Date.now() };
    } catch (err) {
      if (this._chart !== asking) return;
      this._chart = { roomId, hours, error: err.message, at: Date.now() };
    }
    this._drawChart();
  }

  // The chart's card: how far back, then the chart, or what there is instead of one.
  _drawChart(width) {
    const slot = this.shadowRoot.querySelector(".chart-slot");
    const chart = this._chart;
    if (!slot || chart?.roomId !== this._view().roomId) return;
    // The width of the chart already there, read before it is taken out: with it
    // gone the page is shorter and, without its scrollbar, wider than it will be.
    width ??= slot.querySelector(".chart-body")?.clientWidth || undefined;
    const spans = SPANS.map(([hours, name]) =>
      `<button role="radio" aria-checked="${hours === chart.hours}" data-act="chart-span" data-value="${hours}">${name}</button>`).join("");
    const body = chart.error ? `<div class="error">${esc(chart.error)}</div>`
      : !chart.data ? `<p class="caption">Loading…</p>`
      : chart.data.empty ? `<p class="caption">${esc(chart.data.empty)}</p>`
      : `<div class="chart-body"></div>`;
    slot.innerHTML = `<ha-card><div class="card">
        <div class="chart-head"><h2 class="label">History</h2>
          <div class="segmented" role="radiogroup" aria-label="How far back">${spans}</div></div>
        ${body}</div></ha-card>`;
    const into = slot.querySelector(".chart-body");
    if (!into) return;
    this._chartHidden ??= new Set();
    // Drawn to fit a width: drawn again, for the width the slot then has, whenever
    // that is another one. It is when the window changes, and the moment after a
    // first drawing made before the page had a size.
    this._chartWidth = drawChart(into, chart.data, { hidden: this._chartHidden, dark: !!this._hass.themes?.darkMode, width });
    this._chartResize ??= new ResizeObserver(() => {
      const body = this.shadowRoot.querySelector(".chart-body");
      if (body?.clientWidth >= 280 && body.clientWidth !== this._chartWidth) this._drawChart(body.clientWidth);
    });
    this._chartResize.disconnect();
    this._chartResize.observe(into);
  }

  _toggleChartLine(key) {
    if (!this._chartHidden.delete(key)) this._chartHidden.add(key);
    this._drawChart();
  }

  // Everything on a room's Overview around its card, which already shows the status,
  // target, mode and fan, the wait between heating and cooling and Start again:
  // a banner when Local Warming is off, why it feels as it does (under the card), and
  // and recent events (beside it).
  _roomSections(room) {
    const ac = room.ac;
    const banner = room.control_entity && !room.in_control
      ? `<div class="banner" role="status">${icon("power")}<p>Local Warming is off in this room. The AC works as normal.</p>
          <button class="btn quiet" data-act="control_on">Turn on</button></div>`
      : "";
    const why = ac.available && room.feels_like
      ? `<ha-card><div class="card">
          <h2 class="label">Why it feels like ${esc(room.feels_like)}${helpButton("help-feels", "What feels like means")}</h2>
          <div class="tiles">
            <div class="tile"><span class="k">${icon("thermometer")}Air</span><span class="v">${esc(room.room_temperature)}</span></div>
            <div class="tile"><span class="k">${icon("water-percent")}Humidity</span><span class="v">${esc(room.humidity ?? "50% (no sensor)")}</span></div>
            <div class="tile"><span class="k">${icon("fan")}Fan</span><span class="v">${esc(ac.fan ?? "Off")}</span></div>
            ${room.weather ? `<div class="tile"><span class="k">${icon("weather-partly-cloudy")}Outside lately</span><span class="v">${esc(room.weather.average)}</span><span class="e">${esc(room.weather.effect)}</span></div>` : ""}
          </div></div></ha-card>`
      : "";
    const recent = room.recent.length
      ? `<ha-card><div class="card" style="gap:4px">
          <h2 class="label" style="margin-bottom:8px">Events${helpButton("help-events", "What events are")}</h2>
          <div class="events">${room.recent.map((change) => this._event(change, ago(change.time))).join("")}</div>
          <a class="link" href="${BASE}/room/${encodeURIComponent(room.room_id)}/events" data-act="events" data-id="${esc(room.room_id)}">View more</a>
        </div></ha-card>`
      : "";
    // The AC this room runs, as Home Assistant's Device info card shows it, each line
    // opening its page there.
    const link = (href, ico, name, about) =>
      `<a class="device" href="${href}" data-act="device"><span class="ico">${icon(ico)}</span>
          <span class="what"><span>${esc(name)}</span>${about ? `<span>${esc(about)}</span>` : ""}</span>${icon("chevron-right")}</a>`;
    const acDevice = room.ac_device;
    const devices = acDevice
      ? `<ha-card><div class="card devices" style="gap:4px">
          <h2 class="label" style="margin-bottom:8px">Device</h2>
          ${link(`/config/devices/device/${encodeURIComponent(acDevice.id)}`, "air-conditioner", acDevice.name, "The AC this room runs")}
          ${acDevice.model ? `<p class="info">${esc(acDevice.model)}</p>` : ""}
          ${acDevice.manufacturer ? `<p class="info">by ${esc(acDevice.manufacturer)}</p>` : ""}
          ${acDevice.firmware ? `<p class="info">Firmware: ${esc(acDevice.firmware)}</p>` : ""}
          ${link(`/config/integrations/integration/${encodeURIComponent(acDevice.integration.domain)}`, "puzzle-outline", acDevice.integration.name)}
        </div></ha-card>`
      : "";
    return { banner, why, right: `${recent}${devices}` };
  }

  // One change in a room's history: what kind it was, what changed, who by, and when.
  _event(change, when) {
    return `<div class="event">${this._kind(change)}
        <div class="what"><span>${esc(change.text)}</span><span>${esc(change.by)}</span></div>
        <time datetime="${esc(change.time)}">${esc(when)}</time></div>`;
  }

  // Who made a change, where Home Assistant has their picture; else what kind it was.
  _kind(change) {
    return change.picture
      ? `<img class="ico" style="object-fit:cover;border-radius:50%" src="${esc(change.picture)}" alt="${esc(change.who)}" title="${esc(change.who)}">`
      : `<span class="ico">${icon(change.icon)}</span>`;
  }

  // --- A room's history: the Events tab ---

  // The room's changes, newest first, under a heading for each day, 50 at a time.
  // A status update with a change newer than those shown starts the list again from
  // the newest.
  _renderEvents(roomId) {
    const room = this._room(roomId);
    if (!room) return this._noRoom();
    const shown = this._events?.roomId === roomId ? this._events : null;
    const newest = room.recent[0]?.time ?? null;
    if (!shown || (!shown.asking && shown.list && (shown.list[0]?.time ?? null) !== newest)) this._loadEvents(roomId);
    if (this.shadowRoot.querySelector(".events-page") && this._eventsShown === this._events && room.name === this._eventsName) return;
    this._eventsShown = this._events;
    this._eventsName = room.name;
    const events = this._events;
    let body;
    if (events.error) body = `<div class="error">${esc(events.error)}</div>`;
    else if (!events.list) body = `<p class="caption">Loading…</p>`;
    else if (!events.list.length) body = `<ha-card><div class="empty">No events yet.</div></ha-card>`;
    else body = `<ha-card>${this._changesTable(events.list)}
        ${events.more ? `<div class="older"><button class="btn quiet" data-act="older" data-id="${esc(roomId)}" ${events.asking === "older" ? "disabled" : ""}>Show older</button></div>` : ""}
      </ha-card>`;
    this._frame(room.name, "room", `<div class="page events-page">${body}</div>`);
  }

  // Every change shown, newest first, under a row for each day: when, what and who,
  // then what the room, outside and the AC were doing at the time, to see why the room
  // did what it did. What wasn't known then shows as –.
  _changesTable(changes) {
    const shown = (value) => (value == null ? `<span class="none">–</span>` : esc(value));
    const time = (iso) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
    let day = null;
    const rows = changes.map((change) => {
      const d = change.details;
      const heading = this._day(change.time) === day ? "" : `<tr class="day"><th colspan="10">${esc((day = this._day(change.time)))}</th></tr>`;
      const outside = d.outdoor == null ? null : [d.outdoor, d.outdoor_humidity].filter(Boolean).join(", ");
      return `${heading}<tr class="change">
          <td><time datetime="${esc(change.time)}" title="${esc(new Date(change.time).toLocaleString())}">${esc(time(change.time))}</time></td>
          <td class="what"><div>${this._kind(change)}<span>${esc(change.text)}<small>${esc(change.by)}</small></span></div></td>
          <td>${shown(d.target)}</td>
          <td>${shown(d.feels_like)}</td>
          <td>${shown(d.room_temperature)}</td>
          <td>${shown(d.humidity)}</td>
          <td>${shown(outside)}</td>
          <td>${shown(d.shift)}${d.running_average == null ? "" : `<small>average ${esc(d.running_average)}</small>`}</td>
          <td>${esc(d.mode)}, fan ${esc(d.fan)}</td>
          <td>${shown(d.ac)}</td>
        </tr>`;
    });
    const heads = ["Time", "What changed", "Target", "Feels like", "Air", "Humidity", "Outside", "Weather", "Room set to", "AC"];
    return `<div class="table"><table class="changes">
        <thead><tr>${heads.map((head) => `<th scope="col">${head}</th>`).join("")}</tr></thead>
        <tbody>${rows.join("")}</tbody></table></div>`;
  }

  // Today, Yesterday, or the date.
  _day(iso) {
    const date = new Date(iso);
    const today = new Date();
    const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
    if (date.toDateString() === today.toDateString()) return "Today";
    if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
    return date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  }

  // The newest page of a room's events, or with older, the page before those shown.
  async _loadEvents(roomId, older = false) {
    const shown = this._events?.roomId === roomId && this._events.list ? this._events : null;
    if (older && (!shown || shown.asking)) return;
    const asking = { roomId, list: shown?.list ?? null, more: shown?.more, asking: older ? "older" : "newest" };
    this._events = asking;
    if (older) this._render();
    try {
      const page = await this._send("room_events", {
        room_id: roomId,
        ...(older ? { before: shown.list.at(-1).time } : {}),
      });
      if (this._events !== asking) return; // a newer request took its place
      this._events = { roomId, list: older ? [...shown.list, ...page.events] : page.events, more: page.more };
    } catch (err) {
      if (this._events !== asking) return;
      this._events = { roomId, list: shown?.list ?? null, more: shown?.more, error: err.message };
    }
    if (this._view().name === "events") this._render();
  }

  // --- Settings: shared pieces ---

  _setting(key) {
    for (const group of this._config.groups) {
      const setting = group.settings.find((s) => s.key === key);
      if (setting) return setting;
    }
    return null;
  }

  _format(setting, value) {
    if (setting.kind === "choice") return setting.options.find((o) => o.value === value)?.label ?? value;
    if (setting.kind === "switch") return value ? "On" : "Off";
    const unit = setting.unit === "°C" || setting.unit === "°F" ? "°" : setting.unit ? ` ${setting.unit}` : "";
    return `${Number(value).toFixed(decimals(setting))}${unit}`;
  }

  // A setting's value on the page being edited: a room's own, else the house's.
  _settingValue(key, forRoom) {
    const own = forRoom ? this._edit.overrides[key] : this._edit.settings[key];
    return forRoom && own == null ? this._config.house.settings[key] : own;
  }

  // Whether a room's row is its own or the house's.
  _tag(forRoom, custom) {
    return forRoom ? (custom ? `<span class="mark" title="This room"></span>` : `<span class="tag">House</span>`) : "";
  }

  // Puts a room's setting, or several (keys apart by a space), back to the house's.
  _reset(keys, label = "Back to the house setting") {
    return `<button class="reset" data-act="reset" data-key="${keys}" aria-label="${esc(label)}">${icon("restore")}</button>`;
  }

  // A number with − and + either side.
  _stepper(setting, forRoom) {
    const own = !forRoom || this._edit.overrides[setting.key] != null;
    return `<div class="mini">
          <button class="step" data-act="step" data-key="${setting.key}" data-value="-1" aria-label="Less ${esc(setting.label)}">${icon("minus")}</button>
          <span class="num ${own ? "own" : ""}">${esc(this._format(setting, this._settingValue(setting.key, forRoom)))}</span>
          <button class="step" data-act="step" data-key="${setting.key}" data-value="1" aria-label="More ${esc(setting.label)}">${icon("plus")}</button>
        </div>`;
  }

  // One setting row. forRoom: show the house value and let the room differ from it.
  _settingRow(setting, forRoom) {
    const edit = this._edit;
    const house = this._config.house.settings[setting.key];
    const own = forRoom ? edit.overrides[setting.key] : edit.settings[setting.key];
    const custom = forRoom && own != null;
    const value = this._settingValue(setting.key, forRoom);
    const status = forRoom
      ? custom
        ? `<span class="mark"></span><span>This room</span>${this._reset(setting.key)}`
        : `<span class="tag">House</span>`
      : "";
    if (setting.kind === "switch") {
      return `<div class="item number"><div class="what" style="flex:1"><span>${esc(setting.label)}</span>${setting.help ? `<small>${esc(setting.help)}</small>` : ""}</div>${status}
        <ha-switch data-key="${setting.key}" ${value ? "checked" : ""} aria-label="${esc(setting.label)}"></ha-switch></div>`;
    }
    if (setting.kind === "choice") {
      return `<div class="item block"><span class="row-head">${esc(setting.label)}<span class="val ${custom ? "custom" : ""}">${status}</span></span>
        <div class="segmented" role="radiogroup" aria-label="${esc(setting.label)}">${setting.options
          .map((o) => `<button role="radio" aria-checked="${o.value === value}" data-act="choose" data-key="${setting.key}" data-value="${o.value}">${esc(o.label)}</button>`)
          .join("")}</div></div>`;
    }
    const reset = custom ? this._reset(setting.key, `Back to the house setting (${this._format(setting, house)})`) : "";
    return `<div class="item number">
        <div class="what"><span>${esc(setting.label)}</span>${setting.help ? `<small>${esc(setting.help)}</small>` : ""}</div>
        ${this._tag(forRoom, custom)}${reset}
        ${this._stepper(setting, forRoom)}</div>`;
  }

  // Two settings on one row under one label, such as a range's low and high ends. A "?"
  // opens the longer help when there is some.
  _pairRow(low, high, forRoom) {
    const custom = forRoom && [low, high].some((s) => this._edit.overrides[s.key] != null);
    const reset = custom ? this._reset(`${low.key} ${high.key}`) : "";
    const more = low.more.length
      ? `<button class="help" data-act="help" data-key="${low.key}" aria-label="How to find the ${esc(low.row_label.toLowerCase())}">${icon("help-circle-outline")}</button>
        <dialog class="more" data-help="${low.key}" aria-label="${esc(low.row_label)}">
          <h2>${esc(low.row_label)}</h2>${low.more.map((p) => `<p>${esc(p)}</p>`).join("")}
          <div class="actions"><button class="btn primary" data-act="close-help" data-key="${low.key}">Got it</button></div>
        </dialog>`
      : "";
    return `<div class="item block pair">
        <span class="row-head"><span class="what"><span class="label-line">${esc(low.row_label)}${more}</span>${low.help ? `<small>${esc(low.help)}</small>` : ""}</span>${this._tag(forRoom, custom)}${reset}</span>
        <div class="range">${this._stepper(low, forRoom)}<span class="to">to</span>${this._stepper(high, forRoom)}</div></div>`;
  }

  // first: extra content at the top of a group, by group key (the house's weather pickers).
  _settingGroups(forRoom, first = {}) {
    const skip = new Set(forRoom ? this._config.room_only_by_question : []);
    // A setting that does nothing while its switch is off is hidden with it.
    for (const group of this._config.groups) for (const s of group.settings) if (s.shown_when && !this._settingValue(s.shown_when, forRoom)) skip.add(s.key);
    return this._config.groups
      .map((group) => {
        const paired = new Set(group.settings.map((s) => s.row_with).filter(Boolean));
        const rows = group.settings.filter((s) => !skip.has(s.key) && !paired.has(s.key));
        const about = `<p class="hint">${esc(group.description)}${forRoom ? " Uses the house settings unless changed here." : ""}</p>`;
        if (group.collapsed && !this._advanced) {
          return `<section class="group"><h2 class="label">${esc(group.title)}</h2>${about}
            <div class="list"><div class="item tap" data-act="advanced">${rows.length} settings
              <span class="val">${forRoom ? "The same as the house" : "Rarely need changing"}${icon("chevron-right")}</span></div></div></section>`;
        }
        return `<section class="group"><h2 class="label">${esc(group.title)}</h2>${about}
          ${first[group.key] ?? ""}
          <div class="list">${rows
            .map((s) => (s.row_with ? this._pairRow(s, this._setting(s.row_with), forRoom) : this._settingRow(s, forRoom)))
            .join("")}</div></section>`;
      })
      .join("");
  }

  _changeSetting(key, value) {
    const edit = this._edit;
    if (edit.forRoom) {
      edit.overrides[key] = value;
    } else {
      edit.settings[key] = value;
    }
    this._renderEdit();
  }

  _editAct(act, target, key, value) {
    const edit = this._edit;
    if (!edit) return;
    switch (act) {
      case "advanced":
        this._advanced = true;
        return this._renderEdit();
      case "reset":
        for (const one of key.split(" ")) delete edit.overrides[one];
        return this._renderEdit();
      case "help":
        return this.shadowRoot.querySelector(`dialog[data-help="${key}"]`)?.showModal();
      case "close-help":
        return this.shadowRoot.querySelector(`dialog[data-help="${key}"]`)?.close();
      case "choose":
        return this._changeSetting(key, Number(value));
      case "step": {
        const setting = this._setting(key);
        const next = Number((this._settingValue(key, edit.forRoom) + Number(value) * setting.step).toFixed(decimals(setting)));
        return this._changeSetting(key, Math.min(setting.max, Math.max(setting.min, next)));
      }
      case "remove-sensor":
        edit[value] = edit[value].filter((id) => id !== key);
        return this._renderEdit();
      case "add-sensor":
        edit.adding = value;
        return this._renderEdit();
      case "own-people":
        edit.people = [...this._config.house.people];
        return this._renderEdit();
      case "house-people":
        edit.people = null;
        edit.adding = null;
        return this._renderEdit();
      case "save":
        return this._save(target);
      case "delete":
        return this._delete(target);
    }
  }

  // Inputs that aren't clicks: switches, the name, the fan speed menus, entity pickers.
  _wireInputs() {
    const root = this.shadowRoot;
    const edit = this._edit;
    for (const toggle of root.querySelectorAll("ha-switch[data-key]")) {
      toggle.addEventListener("change", () => this._changeSetting(toggle.dataset.key, toggle.checked));
    }
    root.querySelector("#blows")?.addEventListener("change", (event) => {
      edit.blows_on_people = event.target.checked;
    });
    root.querySelector("#name")?.addEventListener("input", (event) => {
      edit.name = event.target.value;
    });
    for (const menu of root.querySelectorAll("select[data-speed]")) {
      menu.addEventListener("change", () => {
        edit.fan_speeds[menu.dataset.speed] = menu.value || null;
      });
    }
    for (const slot of root.querySelectorAll("[data-picker]")) {
      const picker = document.createElement("ha-selector");
      picker.hass = this._hass;
      const selector = JSON.parse(slot.dataset.selector);
      // Never offer Local Warming's own thermostats and sensors (a room can't read
      // itself), or a sensor this room already has.
      const picked = this._edit?.[slot.dataset.picker];
      selector.entity.exclude_entities = [
        ...Object.values(this._hass.entities ?? {})
          .filter((entity) => entity.platform === "local_warming")
          .map((entity) => entity.entity_id),
        ...(Array.isArray(picked) ? picked : []),
      ];
      picker.selector = selector;
      picker.value = slot.dataset.value || undefined;
      picker.label = slot.dataset.label;
      picker.required = false;
      picker.addEventListener("value-changed", (event) => this._picked(slot.dataset.picker, event.detail.value));
      slot.append(picker);
    }
  }

  _picked(what, value) {
    const edit = this._edit;
    if (what === "ac") {
      edit.ac = value || null;
      this._loadSpeeds();
    } else if (what === "outdoor_temperature" || what === "outdoor_humidity") {
      edit[what] = value || null;
    } else if (value && !edit[what].includes(value)) {
      edit[what] = [...edit[what], value];
      edit.adding = null;
    }
    this._renderEdit();
  }

  _renderEdit() {
    if (!this._edit) return;
    if (this._edit.forRoom) this._renderRoomEdit();
    else this._renderHouseEdit();
    this._wireInputs();
  }

  async _save(button) {
    button.disabled = true;
    this._error = null;
    const edit = this._edit;
    try {
      if (edit.forRoom) {
        const result = await this._send("save_room", {
          ...(edit.roomId ? { room_id: edit.roomId } : {}),
          name: edit.name,
          ac: edit.ac ?? "",
          temperature_sensors: edit.temperature_sensors,
          humidity_sensors: edit.humidity_sensors,
          fan_speeds: edit.fan_speeds,
          blows_on_people: edit.blows_on_people,
          people: edit.people,
          overrides: edit.overrides,
        });
        this._go(`/room/${result.room_id}`);
      } else {
        await this._send("save_house", {
          outdoor_temperature: edit.outdoor_temperature,
          outdoor_humidity: edit.outdoor_humidity,
          people: edit.people,
          settings: edit.settings,
        });
        this._go("");
      }
    } catch (err) {
      this._error = err.message;
      this._renderEdit();
      this.shadowRoot.querySelector(".error")?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  async _delete(button) {
    const edit = this._edit;
    if (!confirm(`Remove ${edit.name}? Its history is deleted too. The AC stays as it is.`)) return;
    button.disabled = true;
    try {
      await this._send("remove_room", { room_id: edit.roomId });
      this._go("");
    } catch (err) {
      button.disabled = false;
      alert(err.message);
    }
  }

  _saveButton(text) {
    return `<button class="btn primary" data-act="save">${esc(text)}</button>`;
  }

  _errorBox() {
    return this._error ? `<div class="error" role="alert">${esc(this._error)}</div>` : "";
  }

  // --- Settings: a room ---

  _startRoom(roomId) {
    const saved = this._config.rooms.find((room) => room.room_id === roomId);
    if (roomId && !saved) {
      this._go("");
      return;
    }
    this._advanced = false;
    this._edit = {
      forRoom: true,
      roomId,
      title: saved?.name,
      name: saved?.name ?? "",
      ac: saved?.ac ?? null,
      temperature_sensors: [...(saved?.temperature_sensors ?? [])],
      humidity_sensors: [...(saved?.humidity_sensors ?? [])],
      fan_speeds: { ...(saved?.fan_speeds ?? {}) },
      blows_on_people: saved?.blows_on_people ?? false,
      people: saved?.people == null ? null : [...saved.people], // null: the house's people
      overrides: { ...(saved?.overrides ?? {}) },
      speeds: null,
      adding: null,
    };
    this._renderEdit();
    if (this._edit.ac) this._loadSpeeds();
  }

  async _loadSpeeds() {
    const edit = this._edit;
    const ac = edit.ac;
    edit.speeds = null; // Loading…, never another AC's speeds
    if (!ac) return;
    const stale = () => this._edit !== edit || edit.ac !== ac; // a newer pick took its place
    try {
      const result = await this._send("ac_fan_speeds", { ac, ...(edit.roomId ? { room_id: edit.roomId } : {}) });
      if (stale()) return;
      edit.speeds = result.speeds;
      edit.fan_speeds = result.mapping;
    } catch (err) {
      if (stale()) return;
      edit.speeds = [];
      this._error = err.message;
    }
    this._renderEdit();
  }

  _sensorList(key, title, selector, optional) {
    const edit = this._edit;
    const chips = edit[key]
      .map((id) => {
        const state = this._hass.states[id];
        const name = state?.attributes.friendly_name ?? id;
        const percent = state?.attributes.unit_of_measurement === "%";
        const number = Number(state?.state);
        const shown = Number.isFinite(number) ? (percent ? Math.round(number) : Math.round(number * 10) / 10) : state?.state;
        const reading = state ? `${shown}${percent ? "%" : "°"}` : "";
        return `<span class="sensor">${esc(name)} <b>${esc(reading)}</b>
          <button data-act="remove-sensor" data-key="${esc(id)}" data-value="${key}" aria-label="Remove ${esc(name)}">${icon("close")}</button></span>`;
      })
      .join("");
    const adding =
      edit.adding === key
        ? `<div class="adding" data-picker="${key}" data-selector='${JSON.stringify(selector)}' data-label="Pick a sensor"></div>`
        : `<button class="add" data-act="add-sensor" data-value="${key}">${icon("plus")}Add</button>`;
    return `<div><span class="caption">${esc(title)}${optional ? ` <span class="tag">optional</span>` : ""}</span>
      <div class="chips">${chips}${adding}</div></div>`;
  }

  // The people a room follows. A room without its own shows the house's, to copy and change.
  _people(forRoom) {
    const edit = this._edit;
    const own = edit.people;
    const shown = own ?? this._config.house.people;
    const chips = shown
      .map((id) => {
        const state = this._hass.states[id];
        const name = state?.attributes.friendly_name ?? id;
        const where = !state || ["unknown", "unavailable"].includes(state.state) ? "" : state.state === "home" ? "Home" : "Away";
        const remove = own ? `<button data-act="remove-sensor" data-key="${esc(id)}" data-value="people" aria-label="Remove ${esc(name)}">${icon("close")}</button>` : "";
        return `<span class="sensor">${esc(name)} <b>${esc(where)}</b>${remove}</span>`;
      })
      .join("");
    let more;
    if (!own) {
      more = `<button class="add" data-act="own-people">${icon("pencil")}Pick people for this room</button>`;
    } else if (edit.adding === "people") {
      more = `<div class="adding" data-picker="people" data-selector='${JSON.stringify({ entity: { domain: "person" } })}' data-label="Pick a person"></div>`;
    } else {
      more = `<button class="add" data-act="add-sensor" data-value="people">${icon("plus")}Add</button>`;
      if (forRoom) more += `<button class="add" data-act="house-people">${icon("restore")}Use the house's people</button>`;
    }
    const caption = forRoom && !own ? "The house's people" : "People";
    return `<div class="list sensors"><div><span class="caption">${caption}</span>
      <div class="chips">${chips || (own ? "" : `<span class="caption">Nobody yet</span>`)}${more}</div></div></div>`;
  }

  _fanSpeeds() {
    const edit = this._edit;
    if (!edit.ac) return `<div class="list"><div class="item dim">Pick the AC first.</div></div>`;
    if (edit.speeds === null) return `<div class="list"><div class="item dim">Loading…</div></div>`;
    if (!edit.speeds.length) return `<div class="list"><div class="item dim">This AC doesn't offer fan speeds.</div></div>`;
    const levels = this._config.fan_speeds;
    const rows = levels
      .map((level, index) => {
        const chosen = edit.fan_speeds[level.value] ?? "";
        const bars = levels.map((_, i) => `<i class="${i <= index ? "on" : ""}" style="height:${6 + i * 3.5}px"></i>`).join("");
        const options = [`<option value="">None</option>`, ...edit.speeds.map((s) => `<option value="${esc(s)}" ${s === chosen ? "selected" : ""}>${esc(s)}</option>`)].join("");
        return `<label class="item ${chosen ? "" : "dim"}"><span class="bars" aria-hidden="true">${bars}</span>${esc(level.label)}
          <select data-speed="${level.value}" aria-label="AC speed for ${esc(level.label)}">${options}</select></label>`;
      })
      .join("");
    return `<p class="hint">AC brands name fan speeds differently. This tells Local Warming which is which.</p>
      <div class="list">${rows}
        <div class="item"><span style="flex:1">The AC blows on where people sit</span>
          <ha-switch id="blows" ${edit.blows_on_people ? "checked" : ""} aria-label="The AC blows on where people sit"></ha-switch></div>
      </div>`;
  }

  _renderRoomEdit() {
    const edit = this._edit;
    const body = `<div class="page narrow">
      ${this._errorBox()}
      <section class="group"><h2 class="label">Room</h2>
        <p class="hint">Tells Local Warming which AC looks after this room.</p>
        <div class="list">
          <label class="item">Name <input id="name" class="textfield" value="${esc(edit.name)}" placeholder="Lounge Room" autocomplete="off"></label>
          <div class="picker" data-picker="ac" data-selector='${JSON.stringify({ entity: { domain: "climate" } })}' data-value="${esc(edit.ac ?? "")}" data-label="AC"></div>
        </div>
      </section>
      <section class="group"><h2 class="label">Sensors</h2>
        <p class="hint">How Local Warming knows how the room feels. Best away from the AC and the sun.</p>
        <div class="list sensors">
          ${this._sensorList("temperature_sensors", "Temperature", { entity: { domain: "sensor", device_class: "temperature" } }, false)}
          ${this._sensorList("humidity_sensors", "Humidity", { entity: { domain: "sensor", device_class: "humidity" } }, true)}
        </div>
      </section>
      <section class="group"><h2 class="label">Fan speeds</h2>${this._fanSpeeds()}</section>
      ${this._settingGroups(true, { people: this._people(true) })}
      ${edit.roomId ? `<button class="btn danger remove" data-act="delete">Remove room</button>` : ""}
    </div>`;
    // A room's Settings tab, under the name it was saved with; or adding a room.
    if (edit.roomId) this._frame(edit.title, "room", body, this._saveButton("Save"));
    else this._frame("Add a room", "close", body, this._saveButton("Add"));
  }

  // --- Settings: the house ---

  _startHouse() {
    this._advanced = false;
    this._edit = {
      forRoom: false,
      outdoor_temperature: this._config.house.outdoor_temperature ?? null,
      outdoor_humidity: this._config.house.outdoor_humidity ?? null,
      people: [...this._config.house.people],
      adding: null,
      settings: { ...this._config.house.settings },
    };
    this._renderEdit();
  }

  _renderHouseEdit() {
    const edit = this._edit;
    const source = { entity: { domain: ["weather", "sensor"] } };
    const unit = this._config.groups.flatMap((group) => group.settings).find((s) => s.kind === "temperature").unit;
    const body = `<div class="page narrow">
      ${this._errorBox()}
      <p class="hint intro">Settings for every room. A room can change any of them in its own settings.<br>
        Temperatures in ${esc(unit)}, the same as Home Assistant. <a href="/config/general">Change it there</a>.</p>
      ${this._settingGroups(false, {
        people: this._people(false),
        outdoor: `<div class="list">
          <div class="picker" data-picker="outdoor_temperature" data-selector='${JSON.stringify(source)}' data-value="${esc(edit.outdoor_temperature ?? "")}" data-label="Outdoor temperature"></div>
          <div class="picker" data-picker="outdoor_humidity" data-selector='${JSON.stringify(source)}' data-value="${esc(edit.outdoor_humidity ?? "")}" data-label="Outdoor humidity (optional)"></div>
        </div>
        <p class="hint">A weather forecast works. An outdoor sensor is more accurate.</p>`,
      })}
    </div>`;
    this._frame(LOGO, "menu", body, this._saveButton("Save"));
  }
}

// After an update, an open page can load the new file next to the old one.
if (!customElements.get("local-warming-panel")) customElements.define("local-warming-panel", LocalWarmingPanel);
