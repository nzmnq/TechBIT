// Everything the cabinet says about a truck, in plain Ukrainian. The words follow the driver's screen
// (firmware/lib/TechBitCabUi/strings_uk.h), so a dispatcher and a driver on the phone name things alike.

const WHEEL = /^([TP])([1-4])-([LR])$/;
const UNIT = { T: "тягача", P: "причепа" };
const NTH = ["", "1-\u2060ша", "2-\u2060га", "3-\u2060тя", "4-\u2060та"]; // The word joiner keeps "3-тя" on one line
const PLURAL = new Intl.PluralRules("uk");
const TIME = new Intl.DateTimeFormat("uk-UA", { hour: "2-digit", minute: "2-digit" });
const DAY = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "long" });
const DAY_YEAR = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "long", year: "numeric" });

export const VIBRATION = ["норма", "підвищена", "висока"];

// What the mechanic can answer. The keys are fixed by the server (LABEL_UK in app/fleet/words.py).
export const FINDINGS = [
  ["brake_caliper", "Гальмо"],
  ["bearing", "Підшипник"],
  ["sensor_cable", "Датчик або кабель"],
  ["false_alarm", "Хибна тривога"],
];

// What happened to the Telegram message about an alarm
export const DELIVERY = {
  queued: "чекає на надсилання",
  sent: "надіслано",
  failed: "не вдалося надіслати, причина в журналі бота",
  dry_run: "лише тут, без Telegram",
};

export const plural = (n, one, few, many) => ({ one, few })[PLURAL.select(n)] || many;
export const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const SHORT = /^(в|у|о|об|з|із|й|і|та|на|до|за|не|по)$/i;
/** Keeps a short word on one line with the word after it: "до 114°", "й поїхав". */
export const tie = (text) => text.split(" ").reduce((line, word, i, all) => `${line}${SHORT.test(all[i - 1]) ? "\u00a0" : " "}${word}`);
export const deg = (celsius) => `${Math.round(celsius)}°`.replace("-", "−");
const known = (value) => value !== null && value !== undefined;

/** Stays on one line: a no-break space before the unit and a word joiner after the slash. */
export const kmh = (value) => `${value}\u00a0км/\u2060год`;

/* ---- Time: always the local time of the person at the screen ---- */

export const clock = (iso) => TIME.format(new Date(iso));

export function atTime(date) {
  return `${date.getHours() === 11 ? "об" : "о"}\u00a0${TIME.format(date)}`;
}

function daysAgo(date, now) {
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((midnight(now) - midnight(date)) / 86400000);
}

export function day(iso, now = new Date()) {
  const date = new Date(iso);
  if (daysAgo(date, now) === 0) return "сьогодні";
  if (daysAgo(date, now) === 1) return "вчора";
  return (date.getFullYear() === now.getFullYear() ? DAY : DAY_YEAR).format(date);
}

export function when(iso, now = new Date()) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "час невідомий" : `${day(iso, now)} ${atTime(date)}`;
}

/* ---- Trucks ---- */

// "ВС 4821 КА" is not split between two lines
const ownName = (v) => (v.label || v.tractor || v.dev_id).replace(/([A-ZА-ЯІЇЄ]{2}) (\d{4}) ([A-ZА-ЯІЇЄ]{2})/g, "$1\u00a0$2\u00a0$3");

/** A made-up truck says so wherever its name is, also after an engineer has renamed it. */
export function truckName(v) {
  const name = ownName(v);
  return v.simulated && !/симулятор/i.test(name) ? `Симулятор: ${name}` : name;
}

// Letters that look the same in both alphabets: a number plate is typed in either of them
const TWINS = { a: "а", b: "в", c: "с", e: "е", h: "н", i: "і", k: "к", m: "м", o: "о", p: "р", t: "т", x: "х", y: "у" };
const bare = (text) => text.toLowerCase().replace(/[a-z]/g, (letter) => TWINS[letter] || letter).replace(/[\s.-]/g, "");

/** Finds a truck by any part of its name, plate or trailer: "daf 4821", "вс4821ка". */
export function matches(v, wanted) {
  const text = bare([truckName(v), v.tractor, v.trailer].join("|"));
  return wanted.split(/\s+/).map(bare).every((word) => text.includes(word)) || text.includes(bare(wanted));
}

/** stop | check | ok | lost: what the dispatcher has to do, not what the server calls it. */
export function kind(v) {
  if (v.status_code === "red" || v.status_code === "moving_red") return "stop";
  if (v.status_code === "yellow") return "check";
  return v.status_code === "offline" ? "lost" : "ok";
}

/** The same in a few words, for the map. A truck that stands already is not told to stop. */
export function kindWords(v) {
  const stop = stands(v) ? "не можна їхати далі" : "треба зупинити";
  const ok = silence(v).toLowerCase() || "усе добре";
  return { stop, check: "треба перевірити", ok, lost: "немає зв’язку" }[kind(v)];
}

// The cab counts anything below 3 km/h as standing too (CabState.cpp, kStoppedSpeedX10)
export const stands = (v) => known(v.kmh) && v.kmh < 3;

/** A truck reports every minute. After three silent minutes its speed and place are history, and the page says so. */
export const stale = (v) => v.age_sec >= 180;

/** Nothing to look at: no alarm, alarms are on, fresh data, all sensors talk and the screen in the cab is charged. */
const fine = (v) => kind(v) === "ok" && v.enabled && !stale(v) && !silence(v) && !v.low_vbus && !v.muted;

export function speed(v) {
  if (stale(v)) return `дані ${atTime(new Date(v.last_seen_utc))}`;
  if (!known(v.kmh)) return "";
  return stands(v) ? "стоїть" : kmh(v.kmh);
}

export function trailerName(v) {
  if (!v.trailer) return "без причепа";
  return v.trailer === "?" ? "причіп без номера" : `причіп ${v.trailer}`;
}

/** "Їде 54 км/год, причіп TL_042". Data older than three minutes are told in the past tense: "О 02:45 їхала". */
export function ride(v) {
  const old = stale(v);
  const move = stands(v) ? (old ? "стояла" : "стоїть") : known(v.kmh) ? `${old ? "їхала" : "їде"} ${kmh(v.kmh)}` : "швидкість невідома";
  return `${cap(`${old && v.online ? `${atTime(new Date(v.last_seen_utc))} ` : ""}${move}`)}, ${trailerName(v)}`;
}

const heard = (w) => w.sev >= 0 || w.open;

/** Which part of a truck that is online does not talk, or "" when all of it does. */
export function silence(v) {
  const tractor = v.wheels.some((w) => w.w[0] === "T" && heard(w));
  const trailer = v.wheels.some((w) => w.w[0] === "P" && heard(w));
  if (!tractor && !trailer) return "Датчики мовчать";
  if (!tractor) return "Датчики тягача мовчать";
  return !trailer && v.trailer ? "Датчики причепа мовчать" : "";
}

/* ---- Wheels ---- */

export function place(code) {
  const m = WHEEL.exec(code || "");
  if (!m) return null;
  const [, unit, axle, letter] = m;
  const side = letter === "L" ? "ліве" : "праве";
  return {
    side,
    otherSide: letter === "L" ? "праве" : "ліве",
    pair: `${unit}${axle}-${letter === "L" ? "R" : "L"}`,
    wheel: `${side} колесо на ${axle}-\u2060й осі ${UNIT[unit]}`,
    where: `${side} на ${axle}-\u2060й осі ${UNIT[unit]}`,
    axle: `${NTH[axle]} вісь ${UNIT[unit]}`,
  };
}

export const wheelAt = (v, code) => v.wheels.find((w) => w.w === code) || null;
export const temp = (w) => (w && !w.open && known(w.c) ? w.c : null);

/* ---- Sentences. A part { hot } is the number that matters, the page shows it in the alarm colour ---- */

/** A reason that this page does not know yet, in the server's words. A bare code tells a person nothing. */
function cause(text) {
  if (!text || /^([A-Z0-9_]+|Норма|Причина невідома)$/.test(text)) return "несправність, причина невідома";
  return text.charAt(0).toLowerCase() + text.slice(1);
}

function tell(reason, at, { t, pair, max, urgent, fallback }) {
  const name = at ? cap(at.wheel) : "";
  const hot = known(t) ? { hot: deg(t) } : null;
  const across = at && known(pair) ? `${at.otherSide} навпроти\u00a0${deg(pair)}` : "";
  const now = hot ? [" Температура ", hot, across ? `, ${across}.` : "."] : [];
  const check = urgent ? "" : " Перевірити на стоянці.";

  if (reason === "ALL_WHEELS_HOT") {
    return ["Усі колеса гарячі", known(max) ? ", найгарячіше " : "", known(max) ? { hot: deg(max) } : "", ". Дати гальмам охолонути."];
  }
  if (!at) return [`${cap(cause(fallback))}.`, check];

  switch (reason) {
    case "TEMP_CRITICAL_BRAKE":
      return [
        hot ? `${name} нагрілося до ` : `${name} перегріте`,
        hot,
        ".",
        across && ` ${cap(across)}.`,
        " Можливо, заклинило гальмо.",
      ];
    case "TEMP_DELTA_HIGH":
      if (hot && known(pair)) return [`${name} гарячіше за ${at.otherSide}: `, hot, ` проти ${deg(pair)}.`, check];
      return [`${name} гарячіше за ${at.otherSide}.`, now, check];
    case "AXLE_TEMP_HIGH":
      return [
        `Уся ${at.axle} гарячіша за іншу`,
        hot && [`: ${at.side} колесо `, hot, known(pair) && `, ${at.otherSide}\u00a0${deg(pair)}`],
        ". Перевірити гальма.",
      ];
    case "ML_BEARING_IMPULSE":
      return [`${name}: удари в підшипнику.`, now, check];
    case "BASELINE_ZSCORE_DRIFT":
      return [`${name} вібрує сильніше, ніж зазвичай.`, now, check];
    case "VIB_SPIKE":
      return [`${name} сильно вібрує.`, now, check];
    case "SENSOR_WEAK_SIGNAL":
      return [`${name}: датчик не працює. Перевірити кабель.`];
    default:
      return [`${name}: ${cause(fallback)}.`, now, check];
  }
}

/** What to do about a red alarm. The list says it in its headline, other pages say it before the sentence. */
export const order = (v) => (kind(v) !== "stop" ? "" : stands(v) ? "Далі їхати не можна. " : "Зупиніть машину. ");

// The driver stood for at least 30 seconds and set off again while the red alarm was on (CabState.cpp)
const DROVE_ON = " Водій зупинявся й поїхав далі.";

const SILENT_MODULE = {
  P0: "Датчики причепа мовчать. Температури його коліс зараз не видно.",
  T0: "Датчики тягача мовчать. Температури його коліс зараз не видно.",
};

const SCREEN_OFF = "Екран цієї машини вимкнено на сторінці «Для інженера»: ні даних, ні тривог від неї не буде.";

/** One or two sentences about the truck right now. */
export function describe(v) {
  const what = kind(v);
  const hottest = v.hottest_wheel || "";
  const at = place(hottest);
  if (what === "ok" || what === "lost") {
    if (!v.enabled) return [SCREEN_OFF, v.last_seen_utc ? ` Останні дані ${when(v.last_seen_utc)}.` : ""];
    const quiet = silence(v);
    if (what === "lost") return [`Немає зв’язку. Останні дані ${when(v.last_seen_utc)}.`];
    if (quiet) return [`${quiet}. ${known(v.max_temp_c) ? `Найгарячіше з решти коліс ${deg(v.max_temp_c)}.` : "Температури коліс зараз не видно."}`];
    return [fine(v) ? "Усе добре." : "Тривог немає.", known(v.max_temp_c) && at ? ` Найгарячіше колесо ${deg(v.max_temp_c)}: ${at.where}.` : ""];
  }
  const gone = !v.enabled ? ` ${SCREEN_OFF}` : v.online ? "" : ` Зв’язку вже немає, останні дані ${when(v.last_seen_utc)}.`;
  if (SILENT_MODULE[hottest]) return [SILENT_MODULE[hottest], gone];

  const wheel = wheelAt(v, hottest);
  const more = v.wheels.filter((w) => w.sev >= 2 && w.w !== hottest && place(w.w) && !(v.reason === "AXLE_TEMP_HIGH" && at && w.w === at.pair));
  const others = more.length > 2 ? `Є тривоги ще на ${more.length} колесах.` : `Перевірити ще ${more.map((w) => place(w.w).wheel).join(" і ")}.`;
  return [
    ...tell(v.reason, at, {
      t: temp(wheel),
      pair: at ? temp(wheelAt(v, at.pair)) : null,
      max: v.max_temp_c,
      urgent: what === "stop",
      fallback: v.reason_uk,
    }),
    wheel && wheel.open && v.reason !== "SENSOR_WEAK_SIGNAL" ? " Датчик температури на ньому не працює." : "",
    more.length && v.reason !== "ALL_WHEELS_HOT" ? ` ${others}` : "",
    v.status_code === "moving_red" ? DROVE_ON : "",
    gone,
  ];
}

/** The one thing worth saying about a calm truck in the list. */
export function calmNote(v) {
  if (!v.enabled) return ["Екран вимкнено, тривог не буде"];
  if (kind(v) === "lost") return [`Останні дані ${when(v.last_seen_utc)}`];
  const quiet = silence(v);
  if (quiet) return [quiet];
  if (v.muted) return known(v.max_temp_c) ? ["Тривоги вимкнено, найгарячіше колесо ", { num: deg(v.max_temp_c) }] : ["Тривоги вимкнено"];
  if (v.low_vbus) return ["Екран у кабіні слабо заряджається"];
  return known(v.max_temp_c) ? ["Найгарячіше колесо ", { num: deg(v.max_temp_c) }] : ["Температури ще немає"];
}

/** The same for one alarm in the list, with the temperatures of that moment. `group` holds all alarms of the breakdown. */
export function describeAlarm(a, group = [a]) {
  if (a.type === "module_lost") return [a.wheel === "T0" ? "Датчики тягача замовкли." : "Датчики причепа замовкли."];
  const text = tell(a.reason, place(a.wheel), {
    t: a.wheel_c,
    pair: a.pair_c,
    max: a.max_temp_c,
    urgent: true,
    fallback: a.reason_uk,
  });
  if (a.unbound) return ["Інша машина поруч або новий причіп цієї, якого водій ще не підтвердив на екрані. ", ...text];
  const impacts = "ML_BEARING_IMPULSE";
  return [
    ...text,
    a.reason !== impacts && group.some((x) => x.reason === impacts) ? " Перед цим був сигнал про удари в підшипнику." : "",
    group.some((x) => x.type === "moving_with_red") ? DROVE_ON : "",
  ];
}

/**
 * One breakdown often raises several alarms: a warning, then a red one, then "drove on". The mechanic looks at the
 * wheel once, so they get one answer. A broken sensor is another breakdown than a hot wheel.
 * The server gives the answer by the same rule: service.label_alert. Returns groups, the newest first.
 */
export function breakdowns(alerts) {
  const groups = [];
  const last = new Map();
  // By time and not by arrival: a cab sends old alarms after the new ones when it gets its connection back
  for (const a of [...alerts].sort((x, y) => new Date(y.ts_utc) - new Date(x.ts_utc) || y.id - x.id)) {
    if (a.type === "trailer_changed" || a.severity < 2) continue;
    const key = [a.dev_id, a.unbound, a.trailer, a.wheel, a.reason === "SENSOR_WEAK_SIGNAL", a.mechanic_label].join();
    const group = last.get(key);
    if (group && new Date(group[group.length - 1].ts_utc) - new Date(a.ts_utc) < 12 * 3600000) {
      group.push(a);
    } else {
      groups.push([a]);
      last.set(key, groups[groups.length - 1]);
    }
  }
  return groups;
}

/** The alarm that speaks for the group: the most serious one, and the latest of those. */
export const worst = (group) => group.reduce((best, a) => (a.severity > best.severity ? a : best));

/* ---- Headline of the first page ---- */

const FEW = ["", "Одну", "Дві", "Три", "Чотири"];
const FEW_TO = ["", "Одній", "Двом", "Трьом", "Чотирьом"];

export function headline(vehicles) {
  const by = (name) => vehicles.filter((v) => kind(v) === name);
  const stop = by("stop");
  const check = by("check").length;
  const machines = (n) => `${FEW[n] || n} ${plural(n, "машину", "машини", "машин")}`;
  if (stop.length) {
    if (!stop.some(stands)) return `${machines(stop.length)} треба зупинити`;
    // At least one of them stands already, so the headline has to be true for both kinds
    const n = stop.length;
    return `${FEW_TO[n] || n} ${plural(n, "машині", "машинам", "машинам")} не можна їхати далі`;
  }
  if (check) return `${machines(check)} треба перевірити`;
  if (by("lost").length === vehicles.length) return "Немає зв’язку з машинами";
  return vehicles.every(fine) ? "Усе добре" : "Тривог немає";
}

/** A quiet line under the headline when there is no alarm. */
export function subline(vehicles) {
  if (vehicles.some((v) => ["stop", "check"].includes(kind(v)))) return "";
  const off = vehicles.filter((v) => !v.enabled);
  if (off.length === 1) return `${truckName(off[0])}: екран вимкнено, тривог від цієї машини не буде.`;
  if (off.length) return `На ${off.length} ${plural(off.length, "машині", "машинах", "машинах")} вимкнено екрани, тривог від них не буде.`;
  const lost = vehicles.filter((v) => kind(v) === "lost").length;
  const quiet = vehicles.filter((v) => kind(v) === "ok" && silence(v));
  if (quiet.length === 1) return `${truckName(quiet[0])}: ${silence(quiet[0]).toLowerCase()}.`;
  if (quiet.length) return `На ${quiet.length} ${plural(quiet.length, "машині", "машинах", "машинах")} мовчать датчики.`;
  if (lost === vehicles.length) return "";
  const late = vehicles.filter((v) => kind(v) === "ok" && stale(v));
  if (late.length === 1) return `${truckName(late[0])}: останні дані ${when(late[0].last_seen_utc)}.`;
  if (late.length) return `Від ${late.length} ${plural(late.length, "машини", "машин", "машин")} кілька хвилин немає нових даних.`;
  if (lost) return `${cap(lost === 1 ? "одна машина" : `${lost} ${plural(lost, "машина", "машини", "машин")}`)} без зв’язку, решта в порядку.`;
  return `${["", "Машина", "Обидві машини"][vehicles.length] || "Усі машини"} на зв’язку.`;
}

const ONE = ["", "одна", "дві", "три", "чотири"];

/** How many inspections still have no answer: "Одна тривога чекає на відповідь механіка". */
export const unanswered = (n) => `${cap(ONE[n] || String(n))} ${plural(n, "тривога чекає", "тривоги чекають", "тривог чекають")} на відповідь механіка`;

/** The same on the first page beside "Усе добре": there it must not sound like an alarm that is on now. */
export const unansweredPast = (n) => `${cap(ONE[n] || String(n))} ${plural(n, "минула тривога", "минулі тривоги", "минулих тривог")} ще без відповіді механіка`;

/* ---- Phone ---- */

/** "+380671234567" -> "067 123 45 67", other countries stay as they are. */
export function phoneText(phone) {
  const m = /^\+380(\d{2})(\d{3})(\d{2})(\d{2})$/.exec(phone || "");
  return m ? `0${m[1]} ${m[2]} ${m[3]} ${m[4]}` : phone || "";
}

/* ---- What went wrong, for the person who pressed the button ---- */

// Codes and texts of the server (FleetError in app/fleet/*.py). The first one that fits wins.
const ERRORS = [
  ["already exists", "Екран із таким ID уже є."], // First: the rest of this text is an ID that a person has typed
  ["offline", "Немає зв’язку із сервером. Перевірте інтернет і спробуйте ще раз."],
  ["invalid_phone", "Це не схоже на номер. Напишіть так: 067\u00a0123\u00a045\u00a067."],
  ["device_not_found", "Цієї машини вже немає в реєстрі. Додайте її на сторінці «Для інженера»."],
  ["vehicle_not_found", "Такої машини вже немає."],
  ["alert_not_found", "Цієї тривоги вже немає. Оновіть сторінку."],
  ["ota_release_not_found", "Цієї прошивки вже немає. Оновіть сторінку."],
  ["server_busy", "Сервер зайнятий. Спробуйте ще раз за кілька секунд."],
  ["Invalid dev_id", "ID екрана має 3–24 знаки: латинські літери, цифри, «_» або «-»."],
  ["payload_too_large", "Файл завеликий. Найбільше 4\u00a0МБ."],
  ["Signature must be", "Підпис має рівно 128 шістнадцяткових знаків, без «sig=»."],
  ["Version must follow", "Версія має вигляд 3.1.0."],
  ["too_many_attempts", "Забагато невдалих спроб. Зачекайте 1\u00a0хвилину."],
  ["invalid_credentials", "Неправильний логін або пароль."],
  ["login_not_kept", "Браузер не зберіг вхід. Дозвольте cookie для цього сайту. Якщо адреса починається з http://, спробуйте https://."],
  ["authentication_required", "Час входу минув. Увійдіть ще раз."],
  ["csrf_rejected", "Сервер прийняв цей запит за чужий. Оновіть сторінку й спробуйте ще раз."],
  ["request_timeout", "Дані надходили надто довго. Перевірте інтернет і спробуйте ще раз."],
  ["invalid_request", "Сервер не прийняв ці дані. Перевірте поля: можливо, якийсь текст задовгий."],
  ["invalid_json", "Сервер не зміг прочитати запит. Оновіть сторінку й спробуйте ще раз."],
  ["Unsupported mechanic label", "Сервер не знає такої відповіді. Оновіть сторінку."],
  ["invalid_device_key", "Ключ екрана неправильний, або екран вимкнено."],
  ["injected_", "Це навмисний збій. Його вмикають на сторінці «Для інженера»."],
  ["not an ESP32 image", "Це не прошивка екрана. Потрібен файл .bin із папки збірки."],
  ["file cannot be empty", "Файл порожній."],
  ["base64", "Не вдалося прочитати файл. Виберіть його ще раз."],
  ["file", "Не вдалося прочитати файл. Виберіть його ще раз."],
  ["internal_error", "Сервер зараз не відповідає як слід. Спробуйте ще раз за хвилину."],
  ["HTTP 5", "Сервер зараз не відповідає як слід. Спробуйте ще раз за хвилину."],
];

export function errorText(err) {
  const { message } = err;
  const found = ERRORS.find(([code]) => message.includes(code));
  if (found) return found[1];
  if (/[а-яіїєґ]/i.test(message)) return message; // Some answers are in Ukrainian already
  return `Не вийшло. Спробуйте ще раз. Якщо не допоможе, передайте інженеру цей код: ${message}`;
}
