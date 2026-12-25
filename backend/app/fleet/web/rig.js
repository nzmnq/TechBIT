// The truck from above, cab up: the same picture the driver has on the screen in the cab.

import { svg } from "./dom.js";
import { cap, deg, place, temp, wheelAt } from "./words.js";

// Sizes in drawing units. The big one has a temperature on every wheel and a number on every axle, the small one shows
// only where the hot wheel is.
const SIZE = {
  big: { width: 220, wheel: [72, 36], gap: 34, step: 44, hitch: 58 },
  mini: { width: 88, wheel: [14, 26], gap: 25, step: 37, hitch: 50 },
};
const TOP = 10;
const BODY = 38;

const reports = (w) => Boolean(w) && (w.open || w.sev >= 0);

/** stop | check | ok | old | broken | silent | none. "broken" has a sensor that does not work, "none" has no sensor, for example the lift axle of a trailer. */
export function wheelState(v, code) {
  const w = wheelAt(v, code);
  if (w && w.open) return w.sev >= 3 ? "stop" : "broken";
  if (reports(w)) return { 3: "stop", 2: "check", 1: "old" }[w.sev] || (w.silent ? "broken" : "ok");
  if (w || reports(wheelAt(v, place(code).pair))) return "silent";
  const unitTalks = v.wheels.some((x) => x.w[0] === code[0] && reports(x));
  return unitTalks || code.startsWith("P1") ? "none" : "silent";
}

/** The usual 2 + 3 axles and any other that sends data. A tractor without a trailer is drawn alone. */
function axles(v) {
  const list = (unit, usual) => {
    const sent = v.wheels.filter((w) => w.w[0] === unit).map((w) => Number(w.w[1]));
    return [...new Set([...usual, ...sent])].sort().map((n) => unit + n);
  };
  const trailer = v.trailer || v.wheels.some((w) => w.w[0] === "P");
  return [...list("T", [1, 2]), ...(trailer ? list("P", [1, 2, 3]) : [])];
}

function say(v, code, state) {
  const w = wheelAt(v, code);
  const tail = { stop: ", червона тривога", check: ", перевірити", old: ", дані старі" }[state] || "";
  const vibration = w && w.silent ? ", датчик вібрації не чути" : "";
  if (w && w.open) return `датчик температури не працює${tail}${vibration}`;
  if (state === "silent") return "немає даних";
  return `${temp(w) === null ? "температура невідома" : deg(temp(w))}${tail}${vibration}`;
}

export function rig(v, { size = "mini", pick = false, selected = null } = {}) {
  const { width, wheel, gap, step, hitch } = SIZE[size];
  const [ww, wh] = wheel;
  const mid = width / 2;
  const rows = [];
  for (const axle of axles(v)) {
    const last = rows[rows.length - 1];
    rows.push({ axle, y: last ? last.y + (last.axle[0] === axle[0] ? step : hitch) : TOP });
  }
  const tractorEnd = rows.filter((r) => r.axle[0] === "T").pop().y + wh;
  const end = rows[rows.length - 1].y + wh;
  const trailer = rows.find((r) => r.axle[0] === "P");
  const block = (cls, y, height, w = BODY) => svg("rect", { class: cls, x: mid - w / 2, y, width: w, height });

  function drawWheel(code, x, y) {
    const state = wheelState(v, code);
    if (size === "mini" && state === "none") return null;
    const g = svg("g", { class: `wheel ${state}` }, svg("rect", { x, y, width: ww, height: wh }));
    if (size === "mini") return g;
    const w = wheelAt(v, code);
    const text = state === "none" ? "" : w && w.open ? "датчик" : temp(w) === null || state === "silent" ? "—" : deg(temp(w));
    if (text) g.append(svg("text", { class: text === "датчик" ? "word" : null, x: x + ww / 2, y: y + wh / 2, dy: ".36em" }, text));
    if (pick && state !== "none") {
      g.append(svg("rect", { class: "ring", x: x - 3, y: y - 3, width: ww + 6, height: wh + 6 }));
      g.setAttribute("role", "button");
      g.setAttribute("tabindex", "0");
      g.setAttribute("data-action", "wheel");
      g.setAttribute("data-wheel", code);
      g.setAttribute("aria-pressed", String(code === selected));
      g.setAttribute("aria-label", `${cap(place(code).wheel)}: ${say(v, code, state)}`);
    }
    return g;
  }

  return svg(
    "svg",
    {
      class: `rig ${size}`,
      viewBox: `0 0 ${width} ${end + 14}`,
      ...(pick ? { role: "group", "aria-label": "Колеса, вигляд згори" } : { "aria-hidden": "true" }),
    },
    rows.map(({ y }) => svg("rect", { class: "metal", x: mid - gap, y: y + wh / 2 - 2, width: 2 * gap, height: 4 })),
    block("metal", TOP + wh - 8, tractorEnd - TOP - wh + 16, 18),
    block("metal", 2, TOP + wh - 4),
    trailer && block("body", trailer.y - 18, end - trailer.y + 30),
    size === "big" && rows.map(({ axle, y }) => svg("text", { class: `axle ${axle[0]}`, x: mid, y: y + wh / 2, dy: ".36em", "aria-hidden": "true" }, axle[1])),
    rows.map(({ axle, y }) => [drawWheel(`${axle}-L`, mid - gap - ww, y), drawWheel(`${axle}-R`, mid + gap, y)]),
  );
}
