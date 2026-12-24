// "Для інженера": cab units and their keys, firmware, export for training, Telegram, link faults and the demo.
// Technical words belong here and only here.

import { h } from "./dom.js";
import { cap, phoneText, plural, when } from "./words.js";

export const MAX_FIRMWARE_BYTES = 4 * 1024 * 1024;
export const UNSIGNED = "Без підпису: екрани відмовлять";

const FAULTS = [
  ["normal", "Норма (200 + ack)"],
  ["http_500", "HTTP 500"],
  ["drop_ack", "200 без ack"],
  ["silent", "Мовчати (таймаут)"],
];

const SCENARIOS = [
  ["seed_fleet", "Заповнити 4 машини"],
  ["yellow_bearing", "Удари в підшипнику"],
  ["red_brake_lock", "Заклинило гальмо"],
  ["moving_with_red", "Поїхав далі з червоною тривогою"],
  ["rehook_trailer", "Інший причіп"],
  ["low_vbus", "Слабка зарядка"],
  ["recover_all", "Усе знову добре"],
];

const size = (bytes) => (bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} КБ` : `${(bytes / 1024 / 1024).toFixed(2)} МБ`);
const field = (id, label, attrs) => h(attrs.type === "file" ? "div.field.wide" : "div.field", null, h("label", { for: id }, label), h("input", { id, name: id, autocomplete: "off", ...attrs }));

/** A second click within a few seconds confirms, so a key or a unit is not lost by accident. */
function sure(s, action, id, name, confirm) {
  const armed = s.confirm === `${action}:${id}`;
  return h("button.quiet", { type: "button", class: armed ? "quiet armed" : "quiet", "data-action": action, "data-id": id, "data-key": action, "aria-label": `${armed ? confirm : name} ${id}` }, armed ? confirm : name);
}

function boards(s) {
  if (!s.devices.length) return h("p.empty", null, "Жодного екрана ще не додано.");
  const cell = (label, ...content) => h("td", { "data-label": label }, content);
  return h("div.scroll", { tabindex: "0", role: "region", "aria-label": "Екрани в кабінах" }, h("table.boards", null,
    h("thead", null, h("tr", null, ["Екран", "Машина", "Прошивка", "Живлення", "Останній пакет", "Ключ", "Дії"].map((name) => h("th", { scope: "col" }, name)))),
    h("tbody", null, s.devices.map((d) => {
      const v = s.fleet.vehicles.find((x) => x.dev_id === d.dev_id);
      return h("tr", { "data-key": d.dev_id, class: d.enabled ? null : "off" },
        cell("Екран", h("b.m", null, d.dev_id), h("small", null, d.enabled ? d.fleet_name : `${d.fleet_name}, вимкнено`)),
        cell("Машина", h("a", { href: `#vehicle=${d.dev_id}` }, d.label || d.tractor || "без назви"), h("small", null, [d.tractor, d.trailer].filter(Boolean).join(" + ")), d.driver_phone && h("small", null, phoneText(d.driver_phone))),
        cell("Прошивка", h("span.m", null, d.fw || "—")),
        cell("Живлення", h("span.m", null, v && v.vbus !== null ? `${v.vbus.toFixed(2)} В` : "—")),
        cell("Останній пакет", h("span", null, d.last_seen_utc ? cap(when(d.last_seen_utc)) : "Ще не було"), h("small", null, `усього ${d.total_records}`), v && v.lat !== null && h("small", null, `${v.lat.toFixed(4)}, ${v.lon.toFixed(4)}`)),
        cell("Ключ", h("span.m", null, `••••${d.key_hint || ""}`)),
        cell("Дії", h("div.rowActs", null,
          sure(s, "key-new", d.dev_id, "Новий ключ", "Точно новий?"),
          h("button.quiet", { type: "button", "data-action": "board-toggle", "data-id": d.dev_id, "data-on": d.enabled ? "0" : "1", "data-key": "toggle", "aria-label": `${d.enabled ? "Вимкнути" : "Увімкнути"} ${d.dev_id}` }, d.enabled ? "Вимкнути" : "Увімкнути"),
          sure(s, "places-erase", d.dev_id, "Стерти координати", "Точно стерти?"),
          sure(s, "board-delete", d.dev_id, "Видалити", "Точно видалити?"))));
    }))));
}

function firmware(s) {
  const active = s.ota.active;
  return [
    h("p", null, active
      ? ["Екрани отримують ", h("b.m", null, `v${active.version}`), `: ${size(active.size_bytes)}, завантажень ${active.download_count}. `, !active.sig && `${UNSIGNED}. `, h("button.quiet", { type: "button", "data-action": "ota-stop" }, "Призупинити")]
      : ["Оновлення не роздається, екрани отримують ", h("code", null, "fw: null"), "."]),
    s.ota.releases.length > 0 && h("ul.lines", null, s.ota.releases.map((r) => h("li", { "data-key": r.version },
      h("b.m", null, `v${r.version}`),
      h("span", null, [size(r.size_bytes), `завантажень ${r.download_count}`, r.notes].filter(Boolean).join(", "), h("small.m", null, `SHA-256 ${r.sha256.slice(0, 16)}…`), h(r.sig ? "small.m" : "small", null, r.sig ? `Підпис ${r.sig.slice(0, 16)}…` : UNSIGNED)),
      r.is_active ? h("span", null, "Роздається") : h("button.quiet", { type: "button", "data-action": "ota-start", "data-id": r.version }, "Роздавати цю")))),
    h("form.fields", { "data-submit": "ota", "data-own": "ota", novalidate: true },
      field("version", "Версія", { placeholder: "3.1.0", pattern: "v?\\d+\\.\\d+\\.\\d+", required: true }),
      field("notes", "Що змінилося", { placeholder: "Пороги підшипника" }),
      field("sig", "Підпис (sig)", { placeholder: "128 шістнадцяткових знаків", pattern: "\\s*[0-9a-fA-F]{128}\\s*", spellcheck: "false" }),
      field("file", "Файл .bin, до 4 МБ", { type: "file", accept: ".bin,application/octet-stream", required: true }),
      h("p.error", { role: "alert" }),
      h("div.acts", null,
        h("button.btn", null, "Завантажити"),
        h("label.choice", null, h("input", { type: "checkbox", name: "activate", checked: true }), h("span", null, "Одразу роздавати")))),
  ];
}

function newKey(s) {
  if (!s.newKey) return null;
  return h("div.newKey", { role: "status", "data-key": "new-key" },
    h("h3", null, "Ключ для ", h("span.m", null, s.newKey.id)),
    h("p", null, "Запишіть його в NVS екрана як ", h("code", null, "X-Device-Key"), ". Після закриття його більше не можна побачити."),
    h("code.secret", { id: "secret" }, s.newKey.key),
    h("div.acts", null,
      h("button.btn.main", { type: "button", "data-action": "key-copy" }, "Копіювати"),
      h("button.btn", { type: "button", "data-action": "key-close" }, "Закрити")));
}

function telegram(f) {
  return [
    h("p", null, f.telegram_live
      ? "LIVE: повідомлення йдуть у Telegram-чат парку, кнопки механіків працюють."
      : ["DRY-RUN: повідомлення лише показуються тут. Для доставки задайте ", h("code", null, "TELEGRAM_BOT_TOKEN"), " і ", h("code", null, "TELEGRAM_CHAT_ID"), " у файлі .env."]),
    f.telegram_recent.length
      ? h("ul.messages", null, f.telegram_recent.map((m) => h("li", { "data-key": `${m.alert_id}-${m.ts_utc}` }, h("small", null, `${when(m.ts_utc)}, тривога ${m.alert_id}, ${m.status}`), h("pre", null, m.text))))
      : h("p.empty", null, "Повідомлень ще не було."),
  ];
}

export function engineerPage(s) {
  const f = s.fleet;
  const download = (format, answered) => h("a.btn", { href: `/api/export/ml?format=${format}&labeled_only=${answered}`, download: true }, format.toUpperCase());
  const locked = f.admin_token_required;
  return [
    h("h1", { tabindex: "-1" }, "Для інженера"),
    h("p.lead", null, "Екрани, прошивки й перевірки. Для щоденної роботи диспетчера ця сторінка не потрібна."),

    h("section.part", { "data-key": "boards" },
      h("h2", null, "Борти і OTA"),
      newKey(s),
      s.devices ? boards(s) : h("div.sk.sk-row"),
      h("h3", null, "Додати екран"),
      h("form.fields", { "data-submit": "board", "data-own": "board", novalidate: true },
        field("dev_id", "ID екрана", { placeholder: "CAB_E1F203", pattern: "[A-Za-z0-9_\\-]{3,24}", required: true, autocapitalize: "characters" }),
        field("fleet_name", "Автопарк", { value: "Львів-Транс", required: true }),
        field("label", "Машина", { placeholder: "DAF XF, ВС 4821 КА" }),
        field("driver_phone", "Телефон водія", { type: "tel", placeholder: "067 123 45 67" }),
        h("button.btn", null, "Додати"),
        h("p.error", { role: "alert" })),
      h("h3", null, "Оновлення прошивки"),
      s.ota ? firmware(s) : h("div.sk.sk-row")),

    h("section.part", { "data-key": "export" },
      h("h2", null, "Дані для навчання моделі"),
      h("ul.lines", null,
        h("li", null, h("b", null, "З відповідями механіка"), h("span", null, `${f.labeled_alerts} ${plural(f.labeled_alerts, "запис", "записи", "записів")}`), h("div.acts", null, download("csv", 1), download("jsonl", 1))),
        h("li", null, h("b", null, "Усі тривоги"), h("span", null, "разом із тими, де відповіді ще немає"), h("div.acts", null, download("csv", 0), download("jsonl", 0))))),

    h("section.part", { "data-key": "telegram" }, h("h2", null, "Telegram"), telegram(f)),

    h("section.part", { "data-key": "faults" },
      h("h2", null, "Перевірка збоїв зв’язку"),
      h("p", null, locked
        ? ["Режим захищено ", h("code", null, "TECHBIT_ADMIN_TOKEN"), ". Перемикайте його запитом до API із заголовком ", h("code", null, "X-Admin-Token"), "."]
        : ["Як сервер відповідає екрану на ", h("code", null, "/api/ingest"), ". Так перевіряють чергу повторів у пам’яті екрана."]),
      h("div.periods", { role: "group", "aria-label": "Режим відповіді" },
        FAULTS.map(([mode, name]) => h("button", { type: "button", "data-action": "fault", "data-mode": mode, disabled: locked, "aria-pressed": String(mode === f.fault_mode) }, name)))),

    f.demo_enabled && h("section.part", { "data-key": "demo" },
      h("h2", null, "Приклад"),
      h("p", null, "Кожна кнопка надсилає пакет від вигаданої машини через справжній ", h("code", null, "/api/ingest"), "."),
      h("div.acts", null, SCENARIOS.map(([key, name]) => h("button.btn", { type: "button", "data-action": "demo", "data-scenario": key }, name)))),
  ];
}
