// The dispatcher cabinet: loads the data, keeps it fresh and reacts to clicks. The pages themselves are in screens.js
// and engineer.js, the wording is in words.js.

import { Chart } from "./chart.js";
import { patch } from "./dom.js";
import { engineerPage, MAX_FIRMWARE_BYTES, UNSIGNED } from "./engineer.js";
import { FleetMap } from "./fleet_map.js";
import { alarmsPage, firstWheel, loginPage, mapPage, noServerPage, trucksPage, truckPage } from "./screens.js";
import { cap, clock, describe, errorText, headline, kind, kindWords, order, phoneText, place, stands, temp, truckName, wheelAt } from "./words.js";

const $ = (id) => document.getElementById(id);
const main = $("main");

const state = {
  route: { page: "trucks", id: null },
  login: false,
  hasLogins: true,
  fleet: null,
  waiting: [],
  answered: [],
  detail: null,
  devices: null,
  ota: null,
  wheel: null, // The one a person has chosen
  first: null, // The one the page has chosen, see holdWheel()
  hours: 24,
  search: "",
  phoneFor: null,
  changing: null,
  newKey: null,
  confirm: null,
  lostAt: null,
  freshAt: null,
};

/* ---- Server ---- */

class NeedsLogin extends Error {}

async function api(method, path, body) {
  let response;
  try {
    response = await fetch(path, {
      method,
      cache: "no-store",
      credentials: "same-origin",
      headers: body && { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
      // Without a limit a connection that hangs would leave old data on the page and no word about it
      signal: AbortSignal.timeout?.(body?.data_b64 ? 120000 : 15000),
    });
  } catch (_e) {
    throw new Error("offline");
  }
  const data = await response.json().catch(() => {
    if (response.ok) throw new Error("offline"); // The answer broke off half-way
    return {};
  });
  if (response.status === 401 && path !== "/api/auth/login") {
    openLogin(true);
    throw new NeedsLogin("login");
  }
  if (!response.ok) throw new Error(data.error || data.detail || `HTTP ${response.status}`);
  return data;
}

const get = (path) => api("GET", path);
const post = (path, body = {}) => api("POST", path, body);
const device = (id) => `/api/devices/${encodeURIComponent(id)}`;

async function load() {
  const { page, id } = state.route;
  const hours = page === "map" ? 24 : state.hours;
  const none = Promise.resolve(null);
  const [fleet, waiting, detail, answered, devices, ota] = await Promise.all([
    get("/api/fleet"),
    get("/api/alerts?limit=200&unreviewed=1"),
    id
      ? get(`/api/vehicles/${encodeURIComponent(id)}?hours=${hours}&limit=160`).catch((err) => {
        if (err.message === "vehicle_not_found") return null;
        throw err;
      })
      : none,
    page === "alarms" ? get("/api/alerts?limit=200&reviewed=1") : none,
    page === "engineer" ? get("/api/devices") : none,
    page === "engineer" ? get("/api/ota/releases") : none,
  ]);
  announce(state.fleet, fleet);
  if (detail) detail.hours = hours;
  Object.assign(state, { fleet, waiting: waiting.alerts, detail, freshAt: new Date(), lostAt: null });
  if (answered) state.answered = answered.alerts;
  if (devices) state.devices = devices.devices;
  if (ota) state.ota = ota;
}

let running = null;
let again = false;
let timer = 0;

/** One load at a time. A change that comes meanwhile starts one more load, so whoever waits here gets the newest data. */
function refresh() {
  if (state.login) return Promise.resolve();
  if (running) again = true;
  else running = reload();
  return running;
}

async function reload() {
  try {
    do {
      again = false;
      await load();
      render();
    } while (again);
  } catch (err) {
    if (!(err instanceof NeedsLogin)) {
      state.lostAt = state.freshAt || new Date();
      render();
    }
  } finally {
    running = null;
    clearTimeout(timer);
    timer = setTimeout(refresh, state.lostAt ? 5000 : 30000);
  }
}

let burst = 0;
/** Several changes in a row cost one load, and none of them waits for the changes after it. */
function refreshSoon() {
  burst = burst || setTimeout(() => {
    burst = 0;
    refresh();
  }, 220);
}

let stream = null;
let relisten = 0;
function listen() {
  clearTimeout(relisten);
  if (stream) stream.close();
  stream = new EventSource("/api/stream");
  // "connected" comes after every reconnection: something could have happened in between
  for (const type of ["connected", "fleet_update", "alert_labeled", "fault_mode", "devices_updated", "ota_updated"]) {
    stream.addEventListener(type, refreshSoon);
  }
  stream.onerror = () => {
    refreshSoon();
    // The browser reconnects by itself unless the server refused the stream, for example because too many pages are open
    if (stream && stream.readyState === EventSource.CLOSED && !state.login) relisten = setTimeout(listen, 30000);
  };
}

/* ---- Login ---- */

function openLogin(ended = false) {
  if (state.login) return; // Several requests are refused at once, and a person may already be typing
  if (stream) stream.close();
  stream = null;
  clearTimeout(relisten);
  clearTimeout(timer);
  Object.assign(state, { login: true, newKey: null, ended: ended && Boolean(state.fleet) }); // The next person must not see the key of a cab
  $("say").textContent = "";
  render();
  $("pass").focus();
}

function openCabinet() {
  state.login = false;
  listen();
  return refresh();
}

async function start() {
  clearTimeout(timer);
  try {
    const me = await get("/api/auth/me");
    state.hasLogins = me.has_logins;
    if (me.authenticated) await openCabinet();
    else openLogin();
  } catch (_e) {
    state.lostAt = new Date();
    render();
    timer = setTimeout(start, 5000);
  }
}

/* ---- Pages ---- */

const PAGES = {
  trucks: { title: "машини", draw: trucksPage },
  truck: { title: "машина", draw: truckPage },
  map: { title: "карта", draw: mapPage },
  alarms: { title: "тривоги", draw: alarmsPage },
  engineer: { title: "для інженера", draw: engineerPage },
};

function readRoute() {
  const [page, id = null] = location.hash.slice(1).split("=");
  const known = id && /^[A-Za-z0-9_-]{3,24}$/.test(id) ? id : null;
  if (page === "vehicle" && known) return { page: "truck", id: known }; // The address in Telegram messages
  if (page === "map") return { page, id: known };
  if (page === "engineer" && known === "new") return { page, id: null, field: "dev_id" }; // Straight to the form of a new unit
  return { page: page === "alarms" || page === "engineer" ? page : "trucks", id: null };
}

/** A new red alarm is said out loud by a screen reader, whatever page is open. */
function announce(before, now) {
  if (!before) return;
  const known = new Set(before.vehicles.filter((v) => kind(v) === "stop").map((v) => v.dev_id));
  const fresh = now.vehicles.filter((v) => kind(v) === "stop" && !known.has(v.dev_id));
  const plain = (v) => [order(v), ...describe(v)].flat(9).filter(Boolean).map((p) => p.hot || p).join("");
  if (fresh.length) $("say").textContent = fresh.map((v) => `${truckName(v)}. ${plain(v)}`).join(" ");
}

function drawFrame() {
  const { fleet, login, lostAt, route } = state;
  const stop = fleet && !login ? fleet.vehicles.filter((v) => kind(v) === "stop").length : 0;
  const lost = lostAt && fleet && !login;
  document.title = [stop && `Зупинити: ${stop}`, lost && "Немає зв’язку", `WheelGuard: ${login ? "вхід" : PAGES[route.page].title}`].filter(Boolean).join(" | ");
  document.body.dataset.page = login ? "login" : route.page;
  $("nav").hidden = login;
  $("foot").hidden = login || !fleet;
  for (const link of document.querySelectorAll("[data-page]:not(body)")) {
    const here = link.dataset.page === route.page || (link.dataset.page === "trucks" && route.page === "truck");
    if (here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const fault = fleet && !login && fleet.fault_mode !== "normal" && `Іде перевірка збоїв, закінчиться о ${clock(new Date(fleet.fault_until).toISOString())}. ${fleet.fault_mode === "drop_ack"
    ? "Екрани не отримують підтверджень, що їхні дані прийнято."
    : "Сервер не приймає дані від екранів, тож нових тривог тут не буде."}`;
  const strip = lost ? `Немає зв’язку із сервером. Тут дані на ${clock(lostAt.toISOString())}, пробуємо під’єднатися.` : fault || "";
  if ($("strip").textContent !== strip) $("strip").textContent = strip;
  $("strip").hidden = !strip;
  if (!fleet) return;
  const names = new Set(fleet.vehicles.map((v) => v.fleet_name));
  $("fleet").textContent = !login && names.size === 1 ? [...names][0] : "";
  $("simulated").hidden = !fleet.vehicles.some((v) => v.simulated);
}

/**
 * A red alarm has to be seen whatever is open. The first page shows its trucks itself until it is scrolled down, the
 * pages of one truck show that truck. For all other trucks to stop there is a red line under the menu.
 */
function drawUrgent() {
  const { fleet, login, route } = state;
  const seen = (v) => {
    if (route.page !== "trucks") return v.dev_id === route.id;
    const card = main.querySelector(`[data-key="stop-${v.dev_id}"]`);
    return Boolean(card) && card.getBoundingClientRect().bottom > 120;
  };
  const rest = fleet && !login ? fleet.vehicles.filter((v) => kind(v) === "stop" && !seen(v)) : [];
  const text = rest.length === 1 ? `${truckName(rest[0])}: ${kindWords(rest[0])}` : rest.length ? headline(rest) : "";
  const line = $("urgent");
  if (line.firstElementChild.textContent !== text) line.firstElementChild.textContent = text;
  line.href = rest.length === 1 ? `#vehicle=${rest[0].dev_id}` : "#trucks";
  line.hidden = !text;
}

/** The wheel shown first stays there while the state of the truck is the same, so the chart does not swap its lines. */
function holdWheel() {
  const v = state.route.page === "truck" && state.fleet.vehicles.find((x) => x.dev_id === state.route.id);
  if (!v) return;
  const what = kind(v);
  const why = [v.dev_id, what, what === "stop" || what === "check" ? v.hottest_wheel : ""].join();
  if (state.first && state.first.why === why && wheelAt(v, state.first.code)) return;
  state.first = { why, code: firstWheel(v) };
}

function drawChart() {
  const host = main.querySelector('[data-own="chart"]');
  if (!host) return;
  const { detail, route } = state;
  const ready = detail && detail.vehicle.dev_id === route.id && detail.hours === state.hours;
  host.classList.toggle("busy", !ready);
  if (!ready) return;
  const code = state.wheel || state.first.code;
  const at = place(code);
  host.chart = host.chart || new Chart(host);
  // Other trucks report every few seconds. Their news must not redraw the chart under the mouse.
  const same = JSON.stringify([code, state.hours, Math.floor(Date.now() / (state.hours * 72000)), detail.history]);
  if (host.chart.same === same) return;
  host.chart.same = same;
  host.chart.set(
    detail.history.map((p) => ({
      ts: p.ts_utc,
      t: Date.parse(p.ts_utc),
      kmh: p.kmh,
      values: [code, at.pair].map((c) => temp(p.wheels.find((w) => w.w === c))),
    })),
    [cap(at.side), `${cap(at.otherSide)} навпроти`],
    state.hours,
  );
}

const mapView = { lat: 49.0, lon: 27.5, zoom: 6, moved: false };
function drawMap() {
  const host = main.querySelector('[data-own="map"]');
  if (!host) return;
  const { route, fleet, detail } = state;
  host.map = host.map || new FleetMap(host, { view: mapView, onPick: (id) => { location.hash = `map=${id}`; } });
  const card = main.querySelector(".panel.open");
  const covered = card && getComputedStyle(card).position === "absolute" ? card.offsetHeight : 0;
  host.map.set(fleet.vehicles, route.id, detail && detail.vehicle.dev_id === route.id ? detail.history : [], covered);
}

let shape = "";
let arrived = false;

function paint() {
  drawFrame();
  if (state.login) patch(main, loginPage(state));
  else if (!state.fleet) {
    if (!state.lostAt) return;
    patch(main, noServerPage());
  } else {
    holdWheel();
    patch(main, PAGES[state.route.page].draw(state));
    drawChart();
    drawMap();
  }
  drawUrgent();
  main.removeAttribute("aria-busy");
  if (!arrived) return;
  scrollTo(0, 0);
  if (state.route.field && !state.devices) return; // The list above the form is still loading and would move it
  arrived = false;
  const field = $(state.route.field);
  (field || main.querySelector("h1"))?.focus({ preventScroll: true });
  if (field) field.scrollIntoView({ block: "center" });
}

/**
 * When a truck changes its place, for example an alarm lifts it out of the calm list, the browser moves it there
 * and its small drawing grows into the big one. Everything else is redrawn at once: a click during a movement is lost.
 */
let movedAt = -Infinity;
let reorderedAt = -Infinity; // The same for the list of alarms: a new one pushes the others down
let listed = "";
function render() {
  const { page, id } = state.route;
  const trucks = state.fleet && !state.login && (page === "trucks" || page === "truck");
  const next = trucks ? JSON.stringify([page, id, page === "trucks" && state.fleet.vehicles.map((v) => [v.dev_id, kind(v), kind(v) === "stop" && stands(v)])]) : "";
  const moved = shape && next && next !== shape;
  shape = next;
  if (moved) movedAt = performance.now();
  const alarms = JSON.stringify([page, id, (page === "alarms" ? state.waiting : page === "truck" && state.detail ? state.detail.alerts : []).map((a) => a.id)]);
  if (alarms !== listed && alarms.split("[")[1] === listed.split("[")[1]) reorderedAt = performance.now();
  listed = alarms;
  // With hundreds of trucks the browser prepares the movement for seconds, and an alarm must not wait for it
  if (moved && state.fleet.vehicles.length <= 60 && document.startViewTransition && document.visibilityState === "visible" && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    // The page is painted even when the browser skips the movement, for example in a hidden tab
    document.startViewTransition(paint).ready.catch(() => {});
  } else {
    paint();
  }
}

addEventListener("hashchange", () => {
  const route = readRoute();
  if (route.page === state.route.page && route.id === state.route.id) return;
  arrived = route.page !== "map" || state.route.page !== "map";
  Object.assign(state, { route, wheel: null, first: null, phoneFor: null, changing: null, newKey: null });
  render();
  refresh();
});

let scrolled = 0;
addEventListener("scroll", () => {
  scrolled = scrolled || requestAnimationFrame(() => {
    scrolled = 0;
    if (state.route.page === "trucks") drawUrgent();
  });
}, { passive: true });

// The map fills the window under the lines about alarms and the connection, however high they are
new ResizeObserver(([news]) => {
  document.documentElement.style.setProperty("--news", `${news.contentRect.height}px`);
  movedAt = reorderedAt = performance.now(); // The whole page has just moved up or down under the finger
}).observe($("news"));

/* ---- Actions ---- */

let toastTimer = 0;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("shown");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("shown"), 4000);
}

/** Runs a request from a button: the button waits, a failure is explained in words. */
async function run(button, work) {
  button.setAttribute("aria-disabled", "true"); // Unlike "disabled" it does not throw the keyboard out of the button
  try {
    await work();
    await refresh();
  } catch (err) {
    if (!(err instanceof NeedsLogin)) toast(errorText(err));
  } finally {
    button.removeAttribute("aria-disabled");
  }
}

/** The form goes away together with the focus, so the focus moves to the button of the same truck, never to another driver. */
function closePhone() {
  const id = state.phoneFor;
  state.phoneFor = null;
  render();
  const card = main.querySelector(`[data-key="stop-${id}"], [data-key="check-${id}"], [data-key="about"], [data-key="panel"]`);
  if (card) (card.querySelector('[data-action="phone-edit"]') || card.querySelector('[data-key="call"]'))?.focus({ preventScroll: true });
}

let confirmTimer = 0;
let armedAt = 0;
function confirmed(name) {
  const yes = state.confirm === name;
  if (yes && performance.now() - armedAt < 700) return false; // The second half of a double click is not a yes
  clearTimeout(confirmTimer);
  state.confirm = yes ? null : name;
  if (!yes) {
    armedAt = performance.now();
    confirmTimer = setTimeout(() => {
      state.confirm = null;
      render();
    }, 4500);
  }
  render();
  return yes;
}

let answerFrom = 0;
let answeredAt = 0;

const actions = {
  skip: () => main.focus(),
  async retry(el) {
    el.disabled = true;
    await start();
    el.disabled = false;
  },
  theme() {
    const root = document.documentElement;
    root.dataset.theme = root.dataset.theme === "day" ? "night" : "day";
    try {
      localStorage.setItem("wheelguard_theme", root.dataset.theme);
    } catch (_e) {
      // Private mode: the choice lives until the page is closed
    }
    nameTheme();
  },
  logout: (el) => run(el, async () => {
    await post("/api/auth/logout");
    openLogin();
  }),
  wheel(el) {
    state.wheel = el.dataset.wheel;
    render();
  },
  hours(el) {
    state.hours = Number(el.dataset.hours);
    render();
    refresh();
  },
  "phone-edit"(el) {
    state.phoneFor = el.dataset.id;
    render();
    main.querySelector(".phoneForm input").select();
  },
  "phone-cancel": closePhone,
  answer(el) {
    // The next alarm slides under the finger. The second half of a double tap must not answer it too,
    // and neither must a tap that was aimed at the alarm that stood here a moment ago.
    const now = performance.now();
    if (answerFrom === Infinity && now - answeredAt > 700) toast("Попередня відповідь ще записується, натисніть за мить ще раз");
    if (now < answerFrom || now - reorderedAt < 900) return;
    answerFrom = Infinity;
    answeredAt = now;
    const ids = el.dataset.ids.split(",");
    const said = el.dataset.label === "unreviewed" ? "відповідь прибрано" : el.textContent.toLowerCase();
    const about = [...state.waiting, ...state.answered, ...(state.detail ? state.detail.alerts : [])].find((a) => String(a.id) === ids[0]);
    const truck = about && state.fleet.vehicles.find((v) => v.dev_id === about.dev_id);
    run(el, async () => {
      await post(`/api/alerts/${ids[0]}/label`, { label: el.dataset.label }); // The server gives it to the whole breakdown
      state.changing = null;
      toast(`Записано: ${truck ? `${truckName(truck)}, ` : ""}${said}`);
    }).finally(() => {
      answerFrom = performance.now() + 900;
    });
  },
  "answer-change"(el) {
    state.changing = Number(el.dataset.id);
    render();
    main.querySelector('.ask [aria-pressed="true"]')?.focus({ preventScroll: true });
  },
  "answer-keep"() {
    const id = state.changing;
    state.changing = null;
    render();
    main.querySelector(`[data-action="answer-change"][data-id="${id}"]`)?.focus({ preventScroll: true });
  },
  fault(el) {
    const { mode } = el.dataset;
    if (mode === "normal" || confirmed(`fault:${mode}`)) run(el, () => post("/api/admin/fault-mode", { mode }));
  },
  "key-new"(el) {
    const { id } = el.dataset;
    if (confirmed(`key-new:${id}`)) {
      run(el, async () => {
        state.newKey = { id, key: (await post(`${device(id)}/rotate-key`)).device_key };
        render();
        $("secret").scrollIntoView({ block: "center" });
      });
    }
  },
  async "key-copy"() {
    try {
      await navigator.clipboard.writeText(state.newKey.key);
      toast("Ключ скопійовано");
    } catch (_e) {
      getSelection().selectAllChildren($("secret"));
      toast("Ключ виділено, скопіюйте його вручну");
    }
  },
  "key-close"() {
    const { id } = state.newKey;
    state.newKey = null;
    render();
    main.querySelector(`[data-action="key-new"][data-id="${id}"]`)?.focus();
  },
  "board-on": (el) => run(el, () => api("PATCH", device(el.dataset.id), { enabled: true })),
  "board-off"(el) {
    const { id } = el.dataset;
    if (confirmed(`board-off:${id}`)) run(el, () => api("PATCH", device(id), { enabled: false }));
  },
  "places-erase"(el) {
    const { id } = el.dataset;
    if (confirmed(`places-erase:${id}`)) {
      run(el, async () => {
        await post(`${device(id)}/erase-locations`);
        toast(`Координати ${id} стерто`);
      });
    }
  },
  "board-delete"(el) {
    const { id } = el.dataset;
    if (confirmed(`board-delete:${id}`)) {
      run(el, async () => {
        await api("DELETE", device(id));
        if (state.newKey && state.newKey.id === id) state.newKey = null;
        toast(`Екран ${id} видалено`);
      });
    }
  },
  "ota-start"(el) {
    const { id } = el.dataset;
    if (confirmed(`ota-start:${id}`)) run(el, () => post(`/api/ota/releases/${encodeURIComponent(id)}/activate`));
  },
  "ota-stop": (el) => run(el, () => post("/api/ota/deactivate")),
};

const inBase64 = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
  reader.onerror = () => reject(new Error("file"));
  reader.readAsDataURL(file);
});

/** The field that an error is about. A lost connection or a busy server is not the fault of any field. */
const WRONG_FIELD = [
  ["already exists", "dev_id"], // First: the rest of this text is an ID that a person has typed
  ["invalid_credentials", "password"],
  ["invalid_phone", "phone"],
  ["invalid_phone", "driver_phone"],
  ["dev_id", "dev_id"],
  ["Version", "version"],
  ["Signature", "sig"],
  ["payload_too_large", "file"],
  ["base64", "file"],
  ["ESP32 image", "file"],
  ["file", "file"],
];

/** Each form returns after a success and throws an error that errorText() can explain. */
const forms = {
  async login(form, values) {
    await post("/api/auth/login", { username: values.username.trim(), password: values.password });
    const me = await get("/api/auth/me");
    state.hasLogins = me.has_logins;
    if (!me.authenticated) throw new Error("login_not_kept"); // Without the cookie the login page would only open again
    form.reset();
    arrived = true;
    await openCabinet();
  },
  async phone(form, values) {
    const old = state.fleet.vehicles.find((x) => x.dev_id === form.dataset.id);
    if (!values.phone.trim() && old && !old.driver_phone) throw new Error("invalid_phone"); // There is nothing to remove
    await api("PATCH", device(form.dataset.id), { driver_phone: values.phone.trim() });
    await refresh();
    const v = state.fleet.vehicles.find((x) => x.dev_id === form.dataset.id);
    toast(v && v.driver_phone ? `Номер збережено: ${phoneText(v.driver_phone)}` : "Номер прибрано");
    closePhone();
  },
  async board(form, values) {
    // The screen makes its ID of capital letters (firmware: CAB_%02X%02X%02X)
    const id = values.dev_id.trim();
    const { device: added, device_key: key } = await post("/api/devices", { ...values, dev_id: /^cab_[0-9a-f]{6}$/i.test(id) ? id.toUpperCase() : id });
    form.reset();
    state.newKey = { id: added.dev_id, key };
    await refresh();
    $("secret").scrollIntoView({ block: "center" });
  },
  async ota(form, values) {
    if (values.file.size > MAX_FIRMWARE_BYTES) throw new Error("payload_too_large");
    const { release } = await post("/api/ota/releases", {
      version: values.version.trim(),
      notes: values.notes.trim(),
      sig: values.sig.trim(),
      activate: values.activate === "on",
      data_b64: await inBase64(values.file),
    });
    form.reset();
    toast(`Прошивку v${release.version} завантажено${release.sig ? "" : `. ${UNSIGNED}`}`);
    await refresh();
  },
};

document.addEventListener("click", (e) => {
  // A new alarm has just moved the cards: this tap was meant for the driver who was here a moment ago
  if (state.route.page === "trucks" && performance.now() - movedAt < 900 && e.target.closest('a[href^="tel:"]')) e.preventDefault();
  const el = e.target.closest("[data-action]");
  if (!el || el.disabled || el.getAttribute("aria-disabled") === "true") return;
  if (el.dataset.action === "skip") e.preventDefault();
  actions[el.dataset.action](el);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && state.phoneFor) closePhone();
  // Wheels are drawn in SVG, which has no button of its own
  const wheel = (e.key === "Enter" || e.key === " ") && e.target.closest('g[role="button"]');
  if (wheel) {
    e.preventDefault();
    actions.wheel(wheel);
  }
});

document.addEventListener("input", (e) => {
  if (e.target.hasAttribute("aria-invalid")) {
    e.target.removeAttribute("aria-invalid");
    e.target.form.querySelector(".error").textContent = "";
  }
  if (e.target.dataset.input !== "search") return;
  state.search = e.target.value;
  render();
});

document.addEventListener("submit", async (e) => {
  const form = e.target;
  e.preventDefault();
  const button = form.querySelector("button:not([type])");
  if (button.getAttribute("aria-disabled") === "true") return;
  const error = form.querySelector(".error");
  const wrong = [...form.elements].find((el) => !el.checkValidity());
  form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
  error.textContent = "";
  if (wrong) {
    wrong.setAttribute("aria-invalid", "true");
    error.textContent = wrong.validity.valueMissing ? `Заповніть поле «${wrong.labels[0].textContent}».` : wrong.dataset.wrong || `Перевірте поле «${wrong.labels[0].textContent}».`;
    wrong.focus();
    return;
  }
  button.setAttribute("aria-disabled", "true");
  try {
    await forms[form.dataset.submit](form, Object.fromEntries(new FormData(form)));
  } catch (err) {
    if (!(err instanceof NeedsLogin)) {
      error.textContent = errorText(err);
      const about = WRONG_FIELD.find(([code, name]) => err.message.includes(code) && form.elements[name]);
      const field = about && form.elements[about[1]];
      if (field) {
        field.setAttribute("aria-invalid", "true");
        field.focus();
        if (field.type === "password") field.select();
        if (form.dataset.submit === "phone") button.scrollIntoView({ block: "nearest" }); // In the card over the map the error pushes it out of sight
      }
    }
  } finally {
    button.removeAttribute("aria-disabled");
  }
});

function nameTheme() {
  const day = document.documentElement.dataset.theme === "day";
  $("theme").textContent = day ? "Темний фон" : "Світлий фон";
  document.querySelector('meta[name="theme-color"]').content = day ? "#e8eef0" : "#1d262d";
}

state.route = readRoute();
arrived = Boolean(state.route.field);
nameTheme();
start();
