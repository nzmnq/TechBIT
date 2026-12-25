// "Для інженера": cab units and their keys, firmware, export for training, Telegram and link faults.
// Technical words belong here and only here.

import { h } from "./dom.js";
import { cap, DELIVERY, phoneText, plural, trailerName, when } from "./words.js";

export const MAX_FIRMWARE_BYTES = 3 * 1024 * 1024;
export const UNSIGNED = "Без підпису: екрани відмовлять";

const FAULTS = [
  ["normal", "Норма (200 + ack)"],
  ["http_500", "HTTP 500"],
  ["drop_ack", "200 без ack"],
  ["silent", "Мовчати (таймаут)"],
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
        cell("Машина", h("a", { href: `#vehicle=${d.dev_id}` }, d.label || d.tractor || "без назви"), h("small", null, [d.tractor, d.trailer === "?" ? trailerName(d) : d.trailer].filter(Boolean).join(" + ")), d.driver_phone && h("small", null, phoneText(d.driver_phone))),
        cell("Прошивка", h("span.m", null, d.fw || "—")),
        cell("Живлення", h("span.m", null, v && v.vbus !== null ? `${v.vbus.toFixed(2)} В` : "—")),
        cell("Останній пакет", h("span", null, d.last_seen_utc ? cap(when(d.last_seen_utc)) : "Ще не було"), h("small", null, `усього ${d.total_records}`), v && v.lat !== null && h("small", null, `${v.lat.toFixed(4)}, ${v.lon.toFixed(4)}`)),
        cell("Ключ", h("span.m", null, `••••${d.key_hint || ""}`)),
        cell("Дії", h("div.rowActs", null,
          sure(s, "key-new", d.dev_id, "Новий ключ", "Точно новий?"),
          d.enabled
            ? sure(s, "board-off", d.dev_id, "Вимкнути", "Точно вимкнути?")
            : h("button.quiet", { type: "button", "data-action": "board-on", "data-id": d.dev_id, "data-key": "board-on", "aria-label": `Увімкнути ${d.dev_id}` }, "Увімкнути"),
          sure(s, "places-erase", d.dev_id, "Стерти координати", "Точно стерти?"),
          sure(s, "board-delete", d.dev_id, "Видалити", "Точно видалити?"))));
    }))));
}

function firmware(s) {
  const active = s.ota.active;
  return [
    h("p", null, active
      ? ["Екрани зі старішою версією отримують ", h("b.m", null, `v${active.version}`), `: ${size(active.size_bytes)}, завантажень ${active.download_count}. `, !active.sig && `${UNSIGNED}. `, h("button.quiet", { type: "button", "data-action": "ota-stop" }, "Призупинити")]
      : ["Оновлення не роздається, екрани отримують ", h("code", null, "fw: null"), "."]),
    s.ota.releases.length > 0 && h("ul.lines", null, s.ota.releases.map((r) => h("li", { "data-key": r.version },
      h("b.m", null, `v${r.version}`),
      h("span", null, [size(r.size_bytes), `завантажень ${r.download_count}`, r.notes].filter(Boolean).join(", "), h("small.m", null, `SHA-256 ${r.sha256.slice(0, 16)}…`), h(r.sig ? "small.m" : "small", null, r.sig ? `Підпис ${r.sig.slice(0, 16)}…` : UNSIGNED)),
      r.is_active ? h("span", null, "Роздається") : sure(s, "ota-start", r.version, "Роздавати цю", "Точно всім екранам?")))),
    h("form.fields", { "data-submit": "ota", "data-own": "ota", novalidate: true },
      field("version", "Версія", { placeholder: "3.1.0", pattern: "v?\\d+\\.\\d+\\.\\d+", required: true, "data-wrong": "Версія має вигляд 3.1.0." }),
      field("notes", "Що змінилося", { maxlength: 240, placeholder: "Пороги підшипника" }),
      field("sig", "Підпис (sig)", { placeholder: "128 шістнадцяткових знаків", pattern: "\\s*[0-9a-fA-F]{128}\\s*", spellcheck: "false", "data-wrong": "Підпис має рівно 128 шістнадцяткових знаків, без «sig=»." }),
      field("file", "Файл .bin, до 3 МБ", { type: "file", accept: ".bin,application/octet-stream", required: true }),
      h("p.error", { role: "alert" }),
      h("div.acts", null,
        h("button.btn", null, "Завантажити"),
        h("label.choice", null, h("input", { type: "checkbox", name: "activate" }), h("span", null, "Одразу роздавати")))),
  ];
}

function newKey(s) {
  if (!s.newKey) return null;
  return h("div.newKey", { role: "status", "data-key": "new-key" },
    h("h3", null, "Ключ для ", h("span.m", null, s.newKey.id)),
    h("p", null, "Підключіть екран через USB і введіть: ", h("code", null, "set devkey КЛЮЧ"), ". Після закриття ключ більше не можна побачити."),
    h("code.secret", { id: "secret" }, s.newKey.key),
    h("div.acts", null,
      h("button.btn.main", { type: "button", "data-action": "key-copy" }, "Копіювати"),
      h("button.btn", { type: "button", "data-action": "key-close" }, "Закрити")));
}

function telegram(f) {
  return [
    h("p", null, f.telegram_live
      ? "Бот надсилає тривоги в групу Telegram, механік відповідає кнопками. Чи дійшло повідомлення, видно нижче."
      : ["Повідомлення лише показуються тут. Щоб бот надсилав їх у групу, додайте його туди й впишіть id групи в ", h("code", null, "ALARM_CHAT_ID"), " у файлі backend/.env. Потім виконайте в папці backend: ", h("code", null, "docker compose up -d"), "."]),
    f.telegram_recent.length
      ? h("ul.messages", null, f.telegram_recent.map((m) => h("li", { "data-key": `${m.alert_id}-${m.ts_utc}` }, h("small", null, `${when(m.ts_utc)}, тривога ${m.alert_id}, ${DELIVERY[m.status] || "стан невідомий"}`), h("pre", null, m.text))))
      : h("p.empty", null, "Повідомлень ще не було."),
  ];
}

export function engineerPage(s) {
  const f = s.fleet;
  const download = (format, answered) => h("a.btn", { href: `/api/export/ml?format=${format}&labeled_only=${answered}`, download: true }, format.toUpperCase());
  return [
    h("h1", { tabindex: "-1" }, "Для інженера"),
    h("p.lead", null, "Екрани, прошивки й перевірки. Для щоденної роботи диспетчера ця сторінка не потрібна."),

    h("section.part", { "data-key": "boards" },
      h("h2", null, "Борти і OTA"),
      newKey(s),
      s.devices ? boards(s) : h("div.sk.sk-row"),
      h("h3", null, "Додати екран"),
      h("form.fields", { "data-submit": "board", "data-own": "board", novalidate: true },
        field("dev_id", "ID екрана", { placeholder: "CAB_E1F203", pattern: "[A-Za-z0-9_\\-]{3,24}", required: true, "data-wrong": "ID екрана має 3–24 знаки: латинські літери, цифри, «_» або «-».", autocapitalize: "characters" }),
        field("fleet_name", "Автопарк", { maxlength: 64, value: "Львів-Транс", required: true }),
        field("label", "Машина", { maxlength: 80, placeholder: "DAF XF, ВС 4821 КА" }),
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
      h("p", null, "Як сервер відповідає екрану на ", h("code", null, "/api/ingest"), ". Так перевіряють чергу повторів у пам’яті екрана. Режим збою сам вимкнеться за 10 хвилин, а доти нові тривоги не надходять нікому."),
      h("div.periods", { role: "group", "aria-label": "Режим відповіді" },
        FAULTS.map(([mode, name]) => h("button", { type: "button", "data-action": "fault", "data-mode": mode, "aria-pressed": String(mode === f.fault_mode) }, s.confirm === `fault:${mode}` ? "Точно ввімкнути?" : name)))),
  ];
}
