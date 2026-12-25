// Temperature of one wheel over time, with the wheel on the other side of the axle for comparison.

import { h, svg } from "./dom.js";
import { cap, clock, day, deg, kmh, when } from "./words.js";

const HEIGHT = 250;
const PAD = { top: 14, right: 52, bottom: 30, left: 44 };
const MINUTE = 60000;
const HOUR = 60 * MINUTE;
const STEPS = [5, 10, 15, 30, 60, 120, 180, 360, 720, 1440, 2880, 7200, 14400].map((m) => m * MINUTE);

/** A single record between two gaps is a dot: a loose cable gives many of them. */
const path = (points) => `${points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("")}${points.length === 1 ? "h0" : ""}`;

/** Round moments of local time. A day is walked by the calendar, because of the clock change in March and October. */
function timeTicks(from, to, most) {
  const step = STEPS.find((s) => (to - from) / s <= most) || STEPS[STEPS.length - 1];
  const tick = new Date(from);
  tick.setHours(0, 0, 0, 0);
  const ticks = [];
  while (tick.getTime() <= to) {
    if (tick.getTime() >= from) ticks.push(tick.getTime());
    if (step >= 24 * HOUR) tick.setDate(tick.getDate() + step / (24 * HOUR));
    else tick.setTime(tick.getTime() + step);
  }
  return ticks;
}

/** When the truck was silent at the start or the end of the period, says since when and until when there are data. */
function covered(points, period) {
  const heard = points.filter((p) => p.values.some((v) => v !== null));
  if (!heard.length) return "";
  const [first, last] = [heard[0], heard[heard.length - 1]];
  const from = Date.now() - first.t < period * 0.9 ? `у цьому проміжку перші дані ${when(first.ts)}` : "";
  const to = Date.now() - last.t > period * 0.1 ? `останні ${from ? "" : "дані "}${when(last.ts)}` : "";
  return from || to ? `${cap([from, to].filter(Boolean).join(", "))}.` : "";
}

export class Chart {
  constructor(host) {
    this.points = [];
    this.legend = h("p.legend");
    this.readout = h("p.readout");
    this.plot = h("div.plot");
    this.rows = h("tbody");
    this.names = h("tr");
    this.table = h("details.asTable", null, h("summary", null, "Показати числами"),
      h("div.scroll", { tabindex: "0", role: "region", "aria-label": "Температура за часом" }, h("table", null, h("thead", null, this.names), this.rows)));
    host.replaceChildren(this.legend, this.readout, this.plot, this.table);

    this.plot.addEventListener("pointermove", (e) => this.point(this.nearest(e)));
    this.plot.addEventListener("pointerdown", (e) => this.point(this.nearest(e)));
    this.plot.addEventListener("pointerleave", (e) => e.pointerType === "mouse" && this.point(null));
    this.plot.addEventListener("focusout", () => this.point(null));
    this.plot.addEventListener("keydown", (e) => this.key(e));
    this.table.addEventListener("toggle", () => this.fillTable());
    this.size = new ResizeObserver(() => this.draw());
    this.size.observe(this.plot);
  }

  /** points: [{ ts, t, values: [wheel, pair], kmh }], names: what the two lines are called, hours: the period asked for */
  set(points, names, hours) {
    const moment = this.points[this.at]?.ts;
    const focused = Boolean(this.chart) && this.chart === document.activeElement;
    this.points = points;
    this.hours = hours;
    this.covered = covered(points, hours * HOUR);
    this.legend.replaceChildren(...names.map((name, i) => h("span", null, h(`i.key.line${i}`), name)));
    this.names.replaceChildren(...["Час", ...names, "Швидкість"].map((name) => h("th", { scope: "col" }, name)));
    this.short = names;
    this.draw();
    this.fillTable();
    // New data must not take the chosen moment away from the person who is reading it
    if (focused) this.chart.focus({ preventScroll: true });
    const again = moment ? points.findIndex((p) => p.ts === moment) : -1;
    if (again >= 0) this.point(again);
  }

  fillTable() {
    if (!this.table.open) return;
    const cell = (v) => h("td.m", null, v === null ? "—" : deg(v));
    this.rows.replaceChildren(...[...this.points].reverse().map((p) =>
      h("tr", null, h("th", { scope: "row" }, when(p.ts)), p.values.map(cell), h("td", null, p.kmh === null ? "—" : kmh(p.kmh)))));
  }

  draw() {
    const width = this.plot.clientWidth;
    this.at = null;
    if (!width) return;
    const { points } = this;
    this.table.hidden = points.length === 0;
    this.legend.hidden = points.length === 0;
    const all = points.flatMap((p) => p.values).filter((v) => v !== null);
    if (!all.length) {
      this.readout.textContent = "";
      this.plot.replaceChildren(h("p.empty", null, `За цей час температури немає.${this.hours < 720 ? " Виберіть довший період." : ""}`));
      return;
    }

    let from = points[0].t;
    const to = points[points.length - 1].t;
    if (to - from < 10 * MINUTE) from = to - 10 * MINUTE;
    const low = Math.floor((Math.min(...all) - 4) / 20) * 20;
    const high = Math.max(low + 60, Math.ceil((Math.max(...all) + 4) / 20) * 20);
    const right = width - PAD.right;
    const bottom = HEIGHT - PAD.bottom;
    this.x = (t) => PAD.left + ((t - from) / (to - from)) * (right - PAD.left);
    this.y = (c) => bottom - ((c - low) / (high - low)) * (bottom - PAD.top);

    const grid = [];
    for (let c = low; c <= high; c += high - low > 120 ? 40 : 20) {
      grid.push(svg("line", { class: "grid", x1: PAD.left, x2: right, y1: this.y(c), y2: this.y(c) }));
      grid.push(svg("text", { class: "tick", x: PAD.left - 10, y: this.y(c), dy: ".35em", "text-anchor": "end" }, deg(c)));
    }
    for (const t of timeTicks(from, to, Math.max(2, Math.floor(width / 110)))) {
      const date = new Date(t);
      const midnight = date.getHours() === 0 && date.getMinutes() === 0;
      grid.push(svg("text", { class: "tick", x: this.x(t), y: HEIGHT - 6, "text-anchor": "middle" }, midnight ? day(date.toISOString()) : clock(date.toISOString())));
    }

    // A gap in the data is a gap in the line. Records come every minute, so the usual step tells what a gap is.
    const steps = points.slice(1).map((p, i) => p.t - points[i].t).sort((a, b) => a - b);
    const gap = Math.max(15 * MINUTE, 3 * (steps[Math.floor(steps.length / 2)] || 0));
    const lines = [1, 0].map((n) => {
      let d = "";
      let run = [];
      points.forEach((p, i) => {
        const broken = p.values[n] === null || (i && p.t - points[i - 1].t > gap);
        if (broken && run.length) {
          d += path(run);
          run = [];
        }
        if (p.values[n] !== null) run.push([this.x(p.t), this.y(p.values[n])]);
      });
      return svg("path", { class: `line${n}`, d: d + path(run) });
    });

    const latest = [1, 0].map((n) => ({ n, p: [...points].reverse().find((p) => p.values[n] !== null) })).filter(({ p }) => p);
    const ends = latest.map(({ n, p }) => svg("circle", { class: `dot line${n}`, r: 5, cx: this.x(p.t), cy: this.y(p.values[n]) }));
    const main = latest.find(({ n }) => n === 0) || latest[0];
    const labels = latest
      .filter(({ n, p }) => n === main.n || Math.abs(this.y(p.values[n]) - this.y(main.p.values[main.n])) > 18 || Math.abs(this.x(p.t) - this.x(main.p.t)) > 44)
      .map(({ n, p }) => svg("text", { class: "end", x: this.x(p.t) + 11, y: this.y(p.values[n]), dy: ".35em" }, deg(p.values[n])));

    this.cross = svg("line", { class: "cross", y1: PAD.top, y2: bottom, visibility: "hidden" });
    this.dots = [1, 0].map((n) => svg("circle", { class: `dot line${n}`, r: 5, visibility: "hidden" }));
    this.chart = svg(
      "svg",
      {
        viewBox: `0 0 ${width} ${HEIGHT}`,
        width,
        height: HEIGHT,
        tabindex: "0",
        role: "slider",
        "aria-label": "Момент часу на графіку. Стрілки пересувають його",
        "aria-valuemin": 0,
        "aria-valuemax": points.length - 1,
      },
      grid, lines, ends, labels, this.cross, this.dots,
    );
    this.plot.replaceChildren(this.chart);
    this.point(null);
  }

  nearest(e) {
    if (!this.chart || !this.points.length) return null;
    const x = e.clientX - this.chart.getBoundingClientRect().left;
    let best = 0;
    this.points.forEach((p, i) => {
      if (Math.abs(this.x(p.t) - x) < Math.abs(this.x(this.points[best].t) - x)) best = i;
    });
    return best;
  }

  key(e) {
    const last = this.points.length - 1;
    const at = this.at ?? last;
    const next = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: last }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    this.point(Math.min(last, Math.max(0, next)));
  }

  /** Shows one moment. When nothing is pointed at, only a screen reader gets the latest one: the page has it already. */
  point(index) {
    if (!this.chart || !this.points.length) return;
    this.at = index;
    const p = this.points[index ?? this.points.length - 1];
    const shown = index !== null;
    const numbers = this.short.map((name, n) => (p.values[n] === null ? "" : `${name.toLowerCase()} ${deg(p.values[n])}`)).filter(Boolean);
    if (p.kmh !== null) numbers.push(p.kmh < 3 ? "стояла" : kmh(p.kmh));
    const moment = `${cap(when(p.ts))}: ${numbers.join(", ") || "немає даних"}`;
    this.readout.textContent = shown ? moment : this.covered;
    this.chart.setAttribute("aria-valuenow", index ?? this.points.length - 1);
    this.chart.setAttribute("aria-valuetext", moment);

    this.cross.setAttribute("visibility", shown ? "visible" : "hidden");
    this.cross.setAttribute("x1", this.x(p.t));
    this.cross.setAttribute("x2", this.x(p.t));
    this.dots.forEach((dot, i) => {
      const value = p.values[1 - i];
      dot.setAttribute("visibility", shown && value !== null ? "visible" : "hidden");
      if (value === null) return;
      dot.setAttribute("cx", this.x(p.t));
      dot.setAttribute("cy", this.y(value));
    });
  }
}
