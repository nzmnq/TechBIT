// The pages a dispatcher uses: trucks, one truck, map, alarms and the login. Every function returns DOM nodes for patch().

import { h, icon, sameThing } from "./dom.js";
import { rig, wheelState } from "./rig.js";
import {
  atTime, breakdowns, calmNote, cap, day, deg, describe, describeAlarm, FINDINGS, fine, headline, kind, kindWords, kmh, measured, phoneText, place, plural,
  matches, order, ride, silence, speed, stale, stands, subline, temp, tie, trailerName, truckName, unanswered, unansweredPast, VIBRATION, wheelAt, when, worst,
} from "./words.js";

const MANY_TRUCKS = 12;

const truckLink = (v) => `#vehicle=${v.dev_id}`;
const say = (parts) => parts.flat(9).filter(Boolean).map((p) => (p.hot ? h("b.hot", null, p.hot) : p.num ? h("span.m", null, p.num) : tie(p)));

/* ---- Pieces ---- */

function phoneForm(v) {
  const id = `phone-${v.dev_id}`;
  return h("form.phoneForm", { "data-submit": "phone", "data-id": v.dev_id, "data-own": "phone", "data-key": id, novalidate: true },
    h("label", { for: id }, "Телефон водія"),
    h("input", { id, name: "phone", type: "tel", autocomplete: "off", value: phoneText(v.driver_phone), placeholder: "067 123 45 67", "aria-describedby": `${id}-error ${id}-note` }),
    h("p.error", { id: `${id}-error`, role: "alert" }),
    h("div", null,
      h("button.btn.main", null, "Зберегти"),
      h("button.btn", { type: "button", "data-action": "phone-cancel" }, "Скасувати")),
    h("p.note", { id: `${id}-note` }, v.driver_phone ? "Щоб прибрати номер, зітріть його й натисніть «Зберегти»." : "Номер побачать лише ті, хто має доступ до кабінету."));
}

function call(s, v, { main = false, big = false, short = false } = {}) {
  if (s.phoneFor === v.dev_id) return phoneForm(v);
  const look = `btn${main ? ".main" : ""}${big ? ".big" : ""}`;
  if (!v.driver_phone) {
    return h(`button.${look}`, { type: "button", "data-key": "add-phone", "data-action": "phone-edit", "data-id": v.dev_id }, icon("phone"), "Додати телефон водія");
  }
  return h(`a.${look}`, { href: `tel:${v.driver_phone}`, "data-key": "call" }, icon("phone"),
    h("span", null, short ? "Подзвонити" : "Подзвонити водію"), " ", h("span.m.number", null, phoneText(v.driver_phone)));
}

const located = (v) => v.lat !== null && v.lon !== null;

function whereLink(v, big) {
  if (!located(v)) return h("span.soft", { "data-key": "where" }, "Місце невідоме");
  return h(big ? "a.btn.big" : "a.btn", { href: `#map=${v.dev_id}`, "data-key": "where" }, icon("pin"),
    !v.online || !measured(v) ? "Де була востаннє" : stale(v) ? `Де була ${atTime(new Date(v.last_seen_utc))}` : "Де вона зараз");
}

/** In the pilot mode the unit stays silent, so the driver may not know about the alarm on this card. */
const mutedNote = (v) => v.muted && h("p.note", null, "Тривоги вимкнено: екран у кабіні міг не попередити водія.");

function stopCard(s, v) {
  const card = h("article.card.stop", { "data-key": `stop-${v.dev_id}` },
    h("div", null,
      h("h2", null, h("a", { href: truckLink(v) }, truckName(v))),
      h("p.soft", null, ride(v)),
      h("p.what", null, say(describe(v))),
      mutedNote(v),
      h("div.acts", null, call(s, v, { main: true, big: true }), whereLink(v, true))),
    h("a.look", { href: truckLink(v), "aria-label": `${truckName(v)}: усі колеса` }, sameThing(rig(v, { size: "big" }), `rig-${v.dev_id}`)));
  return sameThing(card, `truck-${v.dev_id}`);
}

function checkCard(s, v) {
  const card = h("article.card.check", { "data-key": `check-${v.dev_id}` },
    sameThing(rig(v), `rig-${v.dev_id}`),
    h("div", null, h("h2", null, h("a", { href: truckLink(v) }, truckName(v))), h("p", null, say(describe(v))), stale(v) && h("p.note", null, `${cap(speed(v))}.`), mutedNote(v)),
    h("div.acts", null, call(s, v, { short: true })));
  return sameThing(card, `truck-${v.dev_id}`);
}

function row(v) {
  const link = h("a.row", { href: truckLink(v) },
    sameThing(rig(v), `rig-${v.dev_id}`),
    h("b", null, truckName(v)),
    h("span.state", null, say(calmNote(v))),
    h("span.move", null, kind(v) === "lost" ? "" : cap(speed(v))),
    icon("forward"));
  return h("li", { "data-key": v.dev_id }, sameThing(link, `truck-${v.dev_id}`));
}

function rows(title, trucks, quiet) {
  if (!trucks.length) return null;
  return h(quiet ? "section.list.calm" : "section.list", { "data-key": title }, h(quiet ? "h2.sr" : "h2", null, title), h("ul", null, trucks.map(row)));
}

/* ---- Trucks ---- */

function welcome(s) {
  return [
    h("h1", { tabindex: "-1" }, "Тут з’являться ваші машини"),
    h("p.lead", null, tie("Спершу інженер вносить екран із кабіни до списку. Щойно екран вийде на зв’язок, машина з’явиться тут сама.")),
    h("div.acts", null,
      h("a.btn.main.big", { href: "#engineer=new" }, "Додати екран")),
  ];
}

/** Calm trucks keep their places: by temperature they would jump under the finger with every new record. */
const byName = (a, b) => truckName(a).localeCompare(truckName(b), "uk", { numeric: true });

const NEARBY = 15 * 60 * 1000;

export function trucksPage(s) {
  const all = s.fleet.vehicles;
  if (!all.length) return welcome(s);
  const by = (name) => all.filter((v) => kind(v) === name);
  const stop = by("stop").sort((a, b) => stands(a) - stands(b)); // A truck that still drives comes first
  const check = by("check");
  const alarms = stop.length + check.length;
  // The search goes through the calm list only: an alarm stays on the screen whatever is typed
  const wanted = s.search.trim();
  const fits = (v) => !wanted || matches(v, wanted);
  const ok = by("ok").filter(fits).sort(byName);
  const lost = by("lost").filter(fits).sort(byName);
  const lead = subline(all);
  const waiting = alarms ? 0 : breakdowns(s.waiting).length;
  // The cab is silent about a trailer that the driver has not confirmed, so only the dispatcher can ask about it
  const nearby = all.filter((v) => s.waiting.some((a) => a.dev_id === v.dev_id && a.unbound && a.severity >= 3 && Date.now() - new Date(a.ts_utc) < NEARBY));
  return [
    h("h1", { tabindex: "-1" }, headline(all)),
    (lead || waiting > 0) && h("p.lead", null, lead, waiting > 0 && [lead && " ", h("a", { href: "#alarms" }, unansweredPast(waiting)), "."]),
    nearby.length > 0 && h("p.lead", null, `${nearby.map(truckName).join(", ")}: поруч червона тривога від причепа, якого водій не підтвердив на екрані. Якщо це його причіп, треба зупинитися. `, h("a", { href: "#alarms" }, "Подивитися")),
    stop.map((v) => stopCard(s, v)),
    check.map((v) => checkCard(s, v)),
    all.length > MANY_TRUCKS && h("div.search", { "data-own": "search", "data-key": "search" },
      h("label.sr", { for: "search" }, "Знайти машину або причіп"),
      h("input", { id: "search", type: "search", value: s.search, placeholder: "Знайти машину або причіп", autocomplete: "off", "data-input": "search" })),
    rows(!alarms ? "Машини на зв’язку" : by("lost").length || !by("ok").every(fine) ? "Решта без тривог" : "З рештою все добре", ok, !alarms),
    rows("Немає зв’язку", lost, false),
    wanted && !ok.length && !lost.length && h("p.empty", null, [...stop, ...check].some(fits) ? "Ця машина вище, серед тривог." : `Нічого не знайдено за словом «${wanted}».`),
  ];
}

/* ---- One truck ---- */

const PERIODS = [[1, "Година"], [24, "Доба"], [168, "Тиждень"], [720, "Місяць"]];

/** The wheel to show first: the one with the alarm, else the hottest, else any that has a sensor. */
export function firstWheel(v) {
  if (wheelAt(v, v.hottest_wheel)) return v.hottest_wheel;
  return v.wheels.length ? v.wheels[0].w : null;
}

function facts(v, code) {
  const at = place(code);
  const wheel = wheelAt(v, code);
  const state = wheelState(v, code);
  const pair = temp(wheelAt(v, at.pair));
  // A sensor that is not heard measures nothing, only the word of an alarm stays: the same as on the driver's screen
  const deaf = wheel && wheel.silent && !(wheel.vib && wheel.sev >= 2);
  const item = (name, value, tone) => h("div", null, h("dt", null, name), h(tone ? `dd.${tone}` : "dd", null, value));
  const own = temp(wheel);
  return [
    h("h2", null, cap(at.wheel)),
    h("dl.facts", { class: `facts ${state}` },
      item("Температура", own === null ? "невідома" : deg(own), own === null ? "" : state === "stop" || state === "check" ? "m.hot" : "m"),
      item(`${cap(at.otherSide)} навпроти`, pair === null ? "невідомо" : deg(pair), pair === null ? "" : "m"),
      item("Вібрація", (wheel && state !== "silent" && !deaf && VIBRATION[wheel.vib]) || "невідома", "")),
    wheel && wheel.open && h("p.note", null, "Датчик температури не працює. Перевірити кабель."),
    wheel && wheel.silent && h("p.note", null, "Датчик вібрації не чути. Перевірити кабель."),
    stale(v) && measured(v) && h("p.note", null, `Новіших даних немає: ці надійшли ${when(v.last_seen_utc)}.`),
    state === "old" && h("p.note", null, "Датчик давно не відповідав, температура може бути стара."),
  ];
}

function trailers(hitches) {
  if (!hitches.length) return null;
  return h("section.part", { "data-key": "trailers" },
    h("h2", null, "Причепи"),
    // When the oldest trailer was hitched is not known: the list begins with the first data of the truck
    h("ul.lines", null, hitches.map((x, i) => h("li", { "data-key": x.id },
      h("b", null, x.trailer === "?" ? "Причіп без номера" : x.trailer || "Без причепа"),
      h("span", null, `${cap([x.to_utc ? "" : "зараз на машині", i === hitches.length - 1 ? "перші дані" : "причепили"].filter(Boolean).join(", "))} ${when(x.from_utc)}${x.to_utc ? `, відчепили ${when(x.to_utc)}` : ""}`)))));
}

export function truckPage(s) {
  const id = s.route.id;
  const v = s.fleet.vehicles.find((x) => x.dev_id === id);
  const back = h("a.back", { href: "#trucks" }, icon("back"), "Усі машини");
  if (!v) {
    return [back, h("h1", { tabindex: "-1" }, "Такої машини немає"), h("p.lead", null, "Її могли видалити зі списку або вона ще не виходила на зв’язок.")];
  }
  const what = kind(v);
  const alarmed = what === "stop" || what === "check";
  const detail = s.detail && s.detail.vehicle.dev_id === id ? s.detail : null;
  const code = v.waiting ? null : s.wheel || s.first.code; // Before the first data there is no wheel to look at
  const groups = detail ? breakdowns(detail.alerts) : [];
  const hidden = v.wheels.length ? null : h("p.empty", null, "Даних від датчиків коліс зараз немає.");
  const wheels = rig(v, { size: "big", pick: !v.waiting, selected: code });
  return [
    back,
    h("header.about", { class: `about ${what}`, "data-key": "about" },
      h("h1", { tabindex: "-1" }, truckName(v)),
      ride(v) && h("p.soft", null, ride(v)),
      h("p.what", null, say([order(v), describe(v)])),
      v.muted && h("p.note", null, "Тривоги вимкнено (пробний режим). Екран у кабіні мовчить, тож водій може не знати про тривогу. Стежте за температурами самі."),
      v.low_vbus && h("p.note", null, "Екран у кабіні слабо заряджається. Перевірити кабель і зарядку."),
      h("div.acts", null,
        call(s, v, { main: alarmed, big: alarmed }),
        whereLink(v, alarmed),
        v.driver_phone && s.phoneFor !== id && h("button.quiet", { type: "button", "data-action": "phone-edit", "data-id": id, "data-key": "edit-phone" }, "Змінити телефон"))),
    h("section.wheels", { "data-key": "wheels", "aria-label": "Колеса" },
      h("div.pick", null,
        sameThing(wheels, `rig-${id}`),
        code && h("p.note", null, `Натисніть на колесо, щоб побачити його графік.${wheels.querySelector(".none") ? " Де немає числа, немає й датчика." : ""}`)),
      h("div.details", null,
        code ? facts(v, code) : hidden,
        code && h("div.periods", { role: "group", "aria-label": "За який час показати температуру" },
          PERIODS.map(([hours, name]) => h("button", { type: "button", "data-action": "hours", "data-hours": hours, "aria-pressed": String(hours === s.hours) }, name))),
        code && h("div.chart", { "data-own": "chart", "data-key": "chart" }))),
    groups.length > 0 && h("section.part", { "data-key": "alarms" }, h("h2", null, "Тривоги цієї машини"), h("div.alarms", null, groups.map((g) => alarm(s, g)))),
    detail && trailers(detail.hitch_history),
  ];
}

/* ---- Alarms ---- */

function answer(s, group, ids) {
  const now = group[0].mechanic_label;
  const known = FINDINGS.find(([key]) => key === now);
  if (known && s.changing !== group[0].id) {
    const [from, who] = (group[0].labeled_by || "").split(/:(.*)/s);
    const by = who ? `, відповідь від ${who}${from === "tg" ? " у Telegram" : ""}` : "";
    return h("div.answer", null, h("p", null, "Огляд показав: ", h("b", null, known[1].toLowerCase()), by),
      h("button.quiet", { type: "button", "data-action": "answer-change", "data-id": group[0].id }, "Змінити"));
  }
  const title = `ask-${group[0].id}`;
  const again = known && [
    h("button.quiet", { type: "button", "data-action": "answer", "data-ids": ids, "data-label": "unreviewed" }, "Прибрати відповідь"),
    h("button.quiet", { type: "button", "data-action": "answer-keep" }, "Скасувати"),
  ];
  return h("div.ask", { role: "group", "aria-labelledby": title },
    h("p", { id: title }, "Що показав огляд?"),
    h("div", null, FINDINGS.map(([key, name]) => h("button.btn", { type: "button", "data-action": "answer", "data-ids": ids, "data-label": key, "aria-pressed": String(key === now) }, name))),
    again && h("div.acts", null, again));
}

/** `title` is the heading level for the truck's name. The page of one truck needs no name. */
function alarm(s, group, title = null) {
  const a = worst(group);
  const first = group[group.length - 1];
  const truck = s.fleet.vehicles.find((v) => v.dev_id === a.dev_id);
  // The speed and the place belong to the alarm that is described, not to the first one of the group
  const then = group.length === 1 ? "" : `${day(first.ts_utc) === day(a.ts_utc) ? atTime(new Date(a.ts_utc)) : when(a.ts_utc)} `;
  const move = a.kmh === null ? "" : `${then}${a.kmh < 3 ? "машина стояла" : `машина їхала ${kmh(a.kmh)}`}`;
  const ride = a.unbound ? "" : cap([move, trailerName(a)].filter(Boolean).join(", "));
  const [from, to] = [when(first.ts_utc), when(group[0].ts_utc)];
  const last = day(first.ts_utc) === day(group[0].ts_utc) ? atTime(new Date(group[0].ts_utc)) : to;
  const more = group.length - 1;
  const times = `${more} ${plural(more, "раз", "рази", "разів")}`;
  const again = more === 1 ? ` і ще раз ${last}` : ` і ще ${times}, востаннє ${last}`;
  const time = `${cap(from)}${!more ? "" : from === to ? ` і ще ${more === 1 ? "раз" : times}` : again}`;
  return h("article.alarm", { "data-key": `alarm-${first.id}`, class: `alarm ${a.severity >= 3 ? "stop" : "check"}` },
    h("div", null,
      title && h(title, null, truck ? h("a", { href: truckLink(truck) }, truckName(truck)) : a.simulated ? "Симулятор" : a.tractor || a.dev_id),
      h("p", null, say(describeAlarm(a, group))),
      h("p.soft", null, `${time}. ${ride ? `${ride}. ` : ""}`,
        located(a) && h("a", { href: `https://maps.google.com/?q=${a.lat},${a.lon}`, target: "_blank", rel: "noopener noreferrer" }, "Де це було")),
      a.muted && !a.unbound && h("p.note", null, "Тривоги були вимкнені (пробний режим): екран у кабіні міг не попередити водія.")),
    answer(s, group, group.map((x) => x.id).join()));
}

export function alarmsPage(s) {
  const waiting = breakdowns(s.waiting);
  const done = breakdowns(s.answered);
  const n = waiting.length;
  const title = n ? unanswered(n) : done.length ? "Усі тривоги розібрані" : "Тривог ще не було";
  return [
    h("h1", { tabindex: "-1" }, title),
    h("p.lead", null, n || done.length
      ? "Після огляду позначте, що знайшов механік. За цими відповідями ми робимо тривоги точнішими."
      : "Коли колесо перегріється або почне бити, запис про це з’явиться тут."),
    n > 0 && h("section.alarms", { "data-key": "waiting", "aria-label": "Чекають на відповідь" }, waiting.map((g) => alarm(s, g, "h2"))),
    done.length > 0 && h("section.part", { "data-key": "done" }, h("h2", null, "Уже з відповіддю"), h("div.alarms", null, done.map((g) => alarm(s, g, "h3")))),
  ];
}

/* ---- Map ---- */

const URGENCY = { stop: 0, check: 1, ok: 2, lost: 3 };
const inOrder = (trucks) => trucks.sort((a, b) => URGENCY[kind(a)] - URGENCY[kind(b)] || byName(a, b));

export function mapPage(s) {
  const all = s.fleet.vehicles;
  const v = all.find((x) => x.dev_id === s.route.id);
  const nowhere = all.filter((x) => !located(x)).map(truckName);
  const nobody = nowhere.length === all.length;
  return [
    h("h1.sr", { tabindex: "-1" }, "Карта"),
    h("div.map", { "data-own": "map", "data-key": "map" }),
    h("aside.panel", { "data-key": "panel", class: v || nobody ? "panel open" : "panel", "aria-label": v ? truckName(v) : "Машини на карті" },
      v
        ? [
          h("div.panelHead", null, h("h2", null, h("a", { href: truckLink(v) }, truckName(v))),
            h("a.close", { href: "#map", "aria-label": "Показати всі машини", title: "Показати всі машини" }, icon("close"))),
          ride(v) && h("p.soft", null, ride(v)),
          h("div", { class: kind(v) }, h("p", null, say([order(v), describe(v)]))),
          h("div.acts", null, call(s, v, { main: kind(v) === "stop", short: true }), h("a.btn", { href: truckLink(v), "data-key": "open" }, "Усі колеса")),
          located(v) && h("a.quiet", { href: `https://maps.google.com/?q=${v.lat},${v.lon}`, target: "_blank", rel: "noopener noreferrer" }, "Відкрити в Google Картах"),
        ]
        : [
          h("h2", null, "Де машини"),
          nobody && h("p.note", null, all.length ? "Жодна машина ще не передала, де вона." : "Машини з’являться на карті, щойно вийдуть на зв’язок."),
          h("ul.places", null, inOrder(all.filter(located)).map((x) => h("li", { "data-key": x.dev_id },
            h("a", { href: `#map=${x.dev_id}` }, h("b", null, truckName(x)), h("span", { class: kind(x) }, cap((kind(x) === "ok" && x.enabled && !silence(x) && speed(x)) || kindWords(x))))))),
        ],
      !nobody && nowhere.length > 0 && h("p.note", null, `Місце невідоме: ${nowhere.join(", ")}.`)),
  ];
}

/* ---- Login, first load and trouble ---- */

export function loginPage(s) {
  return [
    h("section.login", { "data-key": "login" },
      h("h1", { tabindex: "-1" }, "Вхід для диспетчера"),
      s.ended && h("p", null, "Вхід закінчився. Увійдіть ще раз, щоб знову бачити тривоги."),
      !s.hasLogins && h("p", null, "Жодного входу ще не створено. Попросіть інженера виконати в папці backend: ", h("code", null, "docker compose exec panel python -m app.cli dispatcher add dispatcher")),
      h("form", { "data-submit": "login", "data-own": "login", novalidate: true },
        h("div.field", null, h("label", { for: "user" }, "Логін"), h("input", { id: "user", name: "username", value: "dispatcher", autocomplete: "username", autocapitalize: "none", required: true })),
        h("div.field", null, h("label", { for: "pass" }, "Пароль"), h("input", { id: "pass", name: "password", type: "password", autocomplete: "current-password", required: true, "aria-describedby": "login-error" })),
        h("p.error", { id: "login-error", role: "alert" }),
        h("button.btn.main.big", null, "Увійти"))),
  ];
}

export function noServerPage() {
  return [
    h("h1", { tabindex: "-1" }, "Немає зв’язку із сервером"),
    h("p.lead", null, "Перевірте інтернет. Сторінка пробує під’єднатися сама кожні 5 секунд."),
    h("div.acts", null, h("button.btn.main.big", { type: "button", "data-action": "retry" }, "Спробувати зараз")),
  ];
}
