// A room's history chart, for its page in the Local Warming panel.
// Draws what local_warming/room_chart answers: the room's lines, when its AC ran,
// and where the room is heading. Names, units and numbers come from there.
// No build step, no chart library: one SVG.

const esc = (text) =>
  String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// How far back the chart can look, in hours, as local_warming/room_chart takes them.
// The first is what a room's page opens with.
export const SPANS = [
  [6, "6 hours"],
  [24, "24 hours"],
  [72, "3 days"],
  [168, "7 days"],
];

const HEIGHT = 260;
const EDGE = { top: 12, right: 14, bottom: 24, left: 38 };

// The lines keep clear of blue, orange and teal, which mean cooling, heating and fan
// only everywhere in Local Warming. Each colour is its line's, whichever lines show.
export const CHART_STYLE = `
  .chart { --c-feels_like: #6a4ce2; --c-room_temperature: #ee7fac; --c-outdoor: #f2a600; --c-target: var(--secondary-text-color, #666);
    --c-cool: var(--lw-color-cool, #1e8cf5); --c-heat: var(--lw-color-heat, #f2622b); --c-fan_only: var(--lw-color-fan-only, #14b8a6);
    --c-surface: var(--card-background-color, #fff); position: relative; }
  .chart.dark { --c-feels_like: #9887ef; --c-room_temperature: #e24d8b; --c-outdoor: #d28e05; }
  .chart-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .chart-head .segmented { min-width: min(100%, 380px); }
  .chart-head .segmented button { min-height: 32px; font-size: 13px; }
  .chart svg { display: block; width: 100%; height: ${HEIGHT}px; touch-action: pan-y; }
  .chart .grid { stroke: var(--divider-color, rgba(128,128,128,.25)); stroke-width: 1; }
  .chart .axis { fill: var(--secondary-text-color, #666); font-size: 11px; }
  .chart .line { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
  .chart .line.target { stroke-width: 1.5; stroke-dasharray: 5 4; }
  .chart .line.outdoor { stroke-width: 1.5; }
  .chart .line.heading { stroke-dasharray: 1 5; }
  .chart .band { opacity: .16; }
  .chart .now { stroke: var(--secondary-text-color, #666); stroke-width: 1; stroke-dasharray: 2 3; }
  .chart .hair { stroke: var(--primary-text-color, #222); stroke-width: 1; opacity: .5; }
  .chart .dot { stroke: var(--c-surface); stroke-width: 2; }
  .chart .starts text { fill: var(--primary-text-color, #222); font-size: 12px; paint-order: stroke; stroke: var(--c-surface); stroke-width: 4px; stroke-linejoin: round; }
  .chart .legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; color: var(--secondary-text-color, #666); }
  .chart .legend > * { display: inline-flex; align-items: center; gap: 6px; border: 0; background: none; padding: 4px 2px; font: inherit; color: inherit; }
  .chart .legend button { cursor: pointer; border-radius: 6px; }
  .chart .legend button[aria-pressed="false"] { opacity: .45; text-decoration: line-through; }
  .chart .key { width: 16px; height: 0; border-top: 2px solid; flex: none; }
  .chart .key.target { border-top-style: dashed; }
  .chart .key.heading { border-top-style: dotted; }
  .chart .key.ran { height: 10px; width: 10px; border: 0; border-radius: 2px; }
  .chart .tip { position: absolute; top: 0; pointer-events: none; background: var(--c-surface); color: var(--primary-text-color, #222);
    border: 1px solid var(--divider-color, rgba(128,128,128,.3)); border-radius: 8px; padding: 8px 10px; font-size: 13px;
    box-shadow: 0 2px 8px rgba(0,0,0,.2); display: none; flex-direction: column; gap: 3px; white-space: nowrap; z-index: 1; }
  .chart .tip b { font-weight: 500; }
  .chart .tip span { display: flex; align-items: center; gap: 6px; }
  .chart .tip span i { margin-left: auto; padding-left: 14px; font-style: normal; font-variant-numeric: tabular-nums; }
`;

const color = (key) => `var(--c-${key})`;
const degrees = (value) => `${Math.round(value * 10) / 10}°`;
const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const day = (ms) => new Date(ms).toLocaleDateString([], { weekday: "short", day: "numeric" });

// A line's value at a time: the step before it for the target, between its
// neighbours for a reading. Nothing before the line starts.
const valueAt = (line, time) => {
  const points = line.points;
  if (time < points[0][0]) return null;
  let i = points.length - 1;
  while (points[i][0] > time) i -= 1;
  const [at, value] = points[i];
  const next = points[i + 1];
  if (line.step || !next) return value;
  return value + ((next[1] - value) * (time - at)) / (next[0] - at);
};

// Round numbers up the side: a step that gives five lines or fewer.
const scaleY = (values) => {
  let low = Math.min(...values) - 0.3;
  let high = Math.max(...values) + 0.3;
  const step = [0.5, 1, 2, 5, 10, 20].find((size) => (high - low) / size <= 5) ?? 50;
  low = Math.floor(low / step) * step;
  high = Math.ceil(high / step) * step;
  const ticks = [];
  for (let tick = low; tick <= high + 1e-9; tick += step) ticks.push(tick);
  return { low, high, ticks };
};

// Times along the bottom: hours of the day up to a day and a bit, else days.
const ticksX = (from, to, width) => {
  const room = Math.max(2, Math.floor(width / 72));
  const ticks = [];
  const at = new Date(from);
  if (to - from <= 30 * 3600e3) {
    const hours = (to - from) / 3600e3;
    const every = [1, 2, 3, 6, 12].find((size) => hours / size <= room) ?? 12;
    at.setMinutes(0, 0, 0);
    while (at.getTime() < from || at.getHours() % every) at.setHours(at.getHours() + 1);
    for (; at.getTime() <= to; at.setHours(at.getHours() + every)) {
      ticks.push([at.getTime(), at.toLocaleTimeString([], { hour: "numeric" })]);
    }
    return ticks;
  }
  const days = (to - from) / 86400e3;
  const every = Math.ceil(days / room);
  at.setHours(24, 0, 0, 0);
  for (; at.getTime() <= to; at.setDate(at.getDate() + every)) ticks.push([at.getTime(), day(at.getTime())]);
  return ticks;
};

// Draw the chart into a slot. hidden holds the keys of the lines switched off in
// the legend, whose buttons are data-act="chart-line". Answers the width it drew for,
// so the caller can draw it again when the slot turns out another width.
export function drawChart(slot, chart, { hidden, dark, width = slot.clientWidth || 600 }) {
  width = Math.max(280, width);
  const lines = chart.lines.filter((line) => !hidden.has(line.key));
  const heading = hidden.has("heading") ? null : chart.forecast;
  const from = chart.start;
  const to = heading ? heading.to[0] : chart.end;
  const values = lines.flatMap((line) => line.points.map((point) => point[1]));
  if (heading) values.push(heading.from[1], heading.to[1]);
  const { low, high, ticks } = scaleY(values.length ? values : [20, 24]);
  const left = EDGE.left;
  const right = width - EDGE.right;
  const top = EDGE.top;
  const bottom = HEIGHT - EDGE.bottom;
  const x = (time) => left + ((time - from) / (to - from)) * (right - left);
  const y = (value) => bottom - ((value - low) / (high - low)) * (bottom - top);
  const n = (number) => Math.round(number * 10) / 10;

  const grid = ticks
    .map((tick) => `<line class="grid" x1="${left}" x2="${right}" y1="${n(y(tick))}" y2="${n(y(tick))}"/>
      <text class="axis" x="${left - 6}" y="${n(y(tick)) + 4}" text-anchor="end">${degrees(tick)}</text>`)
    .join("");
  const times = ticksX(from, to, right - left)
    .map(([time, text]) => `<text class="axis" x="${n(x(time))}" y="${HEIGHT - 6}" text-anchor="middle">${esc(text)}</text>`)
    .join("");
  // When the AC ran: a faint band the height of the chart, and a solid strip under it.
  const ran = chart.running
    .map((span) => {
      const at = n(x(span.from));
      const wide = Math.max(1, n(x(span.to) - x(span.from)));
      return `<rect class="band" x="${at}" y="${top}" width="${wide}" height="${bottom - top}" fill="${color(span.mode)}"/>
        <rect class="strip" x="${at}" y="${bottom - 4}" width="${wide}" height="4" fill="${color(span.mode)}"/>`;
    })
    .join("");
  const paths = lines
    .map((line) => {
      let path = "";
      let before;
      for (const [time, value] of line.points) {
        const [px, py] = [n(x(time)), n(y(value))];
        path += before === undefined ? `M${px} ${py}` : line.step ? `H${px}V${py}` : `L${px} ${py}`;
        before = py;
      }
      // Readings are kept only when they change: the last one holds until now.
      return `<path class="line ${line.key}" stroke="${color(line.key)}" d="${path}H${n(x(chart.end))}"/>`;
    })
    .join("");
  let ahead = "";
  if (heading) {
    const [fx, fy, tx, ty] = [x(heading.from[0]), y(heading.from[1]), x(heading.to[0]), y(heading.to[1])];
    ahead = `<line class="now" x1="${n(fx)}" x2="${n(fx)}" y1="${top}" y2="${bottom}"/>
      <path class="line heading" stroke="${color("feels_like")}" d="M${n(fx)} ${n(fy)}L${n(tx)} ${n(ty)}"/>`;
    if (heading.starts) {
      const part = (heading.starts.at - heading.from[0]) / (heading.to[0] - heading.from[0]);
      const [sx, sy] = [fx + (tx - fx) * part, fy + (ty - fy) * part];
      // The words sit in the plot's top corner, clear of the lines, which meet at the dot.
      const text = heading.starts.text.replace("{time}", clock(heading.starts.at));
      ahead += `<g class="starts"><circle class="dot" cx="${n(sx)}" cy="${n(sy)}" r="5" fill="${color(heading.starts.mode)}"/>
        <text x="${right}" y="${top + 15}" text-anchor="end">${esc(text)}</text></g>`;
    }
  }
  const modes = [...new Map(chart.running.map((span) => [span.mode, span.name]))];
  const legend = [
    ...chart.lines.map((line) =>
      `<button data-act="chart-line" data-key="${esc(line.key)}" aria-pressed="${!hidden.has(line.key)}">
        <span class="key ${esc(line.key)}" style="color:${color(line.key)}"></span>${esc(line.name)}</button>`),
    chart.forecast
      ? `<button data-act="chart-line" data-key="heading" aria-pressed="${!hidden.has("heading")}">
        <span class="key heading" style="color:${color("feels_like")}"></span>${esc(chart.forecast.name)}</button>`
      : "",
    ...modes.map(([mode, name]) => `<span><span class="key ran" style="background:${color(mode)}"></span>${esc(name)}</span>`),
  ].join("");

  slot.innerHTML = `<div class="chart ${dark ? "dark" : ""}">
      <svg viewBox="0 0 ${width} ${HEIGHT}" role="img" aria-label="${esc(lines.map((line) => line.name).join(", "))}">
        ${ran}${grid}${times}${paths}${ahead}
        <g class="hover" style="display:none"><line class="hair" y1="${top}" y2="${bottom}"/></g>
      </svg>
      <div class="tip" role="status"></div>
      <div class="legend">${legend}</div>
    </div>`;

  // Hover: a hairline at the time under the pointer, and every line's value there.
  const svg = slot.querySelector("svg");
  const hover = slot.querySelector(".hover");
  const tip = slot.querySelector(".tip");
  const hide = () => {
    hover.style.display = "none";
    tip.style.display = "none";
  };
  const show = (event) => {
    const box = svg.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * width;
    if (px < left || px > right) return hide();
    const time = from + ((px - left) / (right - left)) * (to - from);
    const rows = [];
    let dots = "";
    const add = (key, name, value, dotted = false) => {
      rows.push(`<span><span class="key ${dotted ? "heading" : esc(key)}" style="color:${color(key)}"></span>${esc(name)}<i>${degrees(value)}</i></span>`);
      dots += `<circle class="dot" cx="${n(px)}" cy="${n(y(value))}" r="4" fill="${color(key)}"/>`;
    };
    if (time <= chart.end) {
      for (const line of lines) {
        const value = valueAt(line, time);
        if (value !== null) add(line.key, line.name, value);
      }
      const span = chart.running.find((ran) => ran.from <= time && time < ran.to);
      if (span) rows.push(`<span><span class="key ran" style="background:${color(span.mode)}"></span>${esc(span.name)}</span>`);
    } else if (heading) {
      const part = (time - heading.from[0]) / (heading.to[0] - heading.from[0]);
      add("feels_like", heading.name, heading.from[1] + (heading.to[1] - heading.from[1]) * part, true);
    }
    if (!rows.length) return hide();
    hover.innerHTML = `<line class="hair" x1="${n(px)}" x2="${n(px)}" y1="${top}" y2="${bottom}"/>${dots}`;
    hover.style.display = "";
    const when = to - from > 30 * 3600e3 ? `${day(time)}, ${clock(time)}` : clock(time);
    tip.innerHTML = `<b>${esc(when)}</b>${rows.join("")}`;
    tip.style.display = "flex";
    const at = (px / width) * box.width;
    const flip = at + tip.offsetWidth + 16 > box.width;
    tip.style.left = `${Math.max(0, flip ? at - tip.offsetWidth - 12 : at + 12)}px`;
  };
  svg.addEventListener("pointermove", show);
  svg.addEventListener("pointerdown", show);
  svg.addEventListener("pointerleave", hide);
  return width;
}
