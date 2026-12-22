// «Шлях сигналу»: the seven links from the wheel to the dispatcher, each with its live values.
import {$, AXLES, ORIGIN, REASON, app, axleOf, esc, fwAxle, fwWheel, isOpen, moduleOf, num, posWord, select, wheelName} from './app.js';

let link = 0, drawn = '';
const row = (k, v, bad) => `<tr><td>${k}</td><td class="m${bad ? ' hot' : ''}">${v}</td></tr>`;
const table = rows => `<table>${rows.filter(Boolean).join('')}</table>`;
const fig = (id, cap) => `<figure class="fig"><figcaption>${cap}</figcaption><canvas id="${id}"></canvas></figure>`;
const linkWord = ['ще не чув', 'на зв\'язку', 'давно не чути', 'втрачено'];
const seen = w => Math.max(0, w - 1);

// Each link: name, origin, live value for the chain, text, table, figure
const LINKS = [
  {
    name: 'Колесо', src: 'guess', val: c => num(c.w.disc) + '°',
    text: 'Скільки тепла дає гальмо, як воно розходиться по металу і як труситься колесо. Це оцінка для фури 40 т. Її першою треба звірити зі справжньою поїздкою.',
    rows: c => [row('Диск', num(c.w.disc, 1) + ' °C', c.w.disc > 150), row('Супорт', num(c.w.carrier, 1) + ' °C'), row('Цапфа й підшипник', num(c.w.hub, 1) + ' °C'), row('Балка моста', num(c.w.beam, 1) + ' °C'),
      row('Гальмо гріє', num(c.w.brakeW / 1000, 2) + ' кВт'), row('Тре постійно', num(c.w.dragW / 1000, 2) + ' кВт', c.w.dragW > 2000)],
    figs: [['g', 'Прискорення під болтом датчика, g']],
  },
  {
    name: 'Датчики', src: 'guess', val: c => c.sc.uv == null ? '–' : num(c.sc.uv) + ' мкВ',
    text: 'Термопара під болтом гріється повільніше за метал. Датчик стуку перетворює тремтіння на заряд, його чутливість узято середню для таких датчиків.',
    rows: c => [row('Метал під болтом', num(c.w.seat, 1) + ' °C'), row('Спай термопари', num(c.w.tc, 1) + ' °C'), row('Термопара дає', c.w.tcCut ? 'обрив' : num(c.sc.uv, 1) + ' мкВ', c.w.tcCut),
      row('Датчик стуку', c.w.knockCut ? 'обрив' : num(c.sc.mvg / 1000 * 470, 1) + ' пКл/g', c.w.knockCut), row('Стоїть', posWord(c.w.pos))],
    figs: [['g', 'Що трусить датчик, g']],
  },
  {
    name: 'Плата', src: 'calc', val: c => c.sc.code == null ? '–' : `АЦП ${num(c.sc.code)}`,
    text: 'Підсилювач заряду, фільтри й обидва АЦП пораховано за номіналами зі схеми модуля. Перша половина графіка може бути нулями: так прошивка читає стерті буфери.',
    rows: c => [row('На вході АЦП температури', num(c.sc.pin, 1) + ' мкВ'), row('Код ADS1118', num(c.sc.code) + ' × 7,8125 мкВ'), row('Плата гріється до', num(c.sc.board, 1) + ' °C'),
      row('Підсилювач', num(c.sc.mvg, 1) + ' мВ/g'), row('Стертих відліків у вікні', `${c.sc.zeroed} із 768`, c.sc.zeroed > 0), row('Стерто за весь рейс', num((c.m?.zero ?? 0) * 100) + ' %', c.m?.zero > .01),
      row('Живлення модуля', num(c.m?.vin, 1) + ' В', c.m?.vin < 15.2)],
    figs: [['mv', 'Напруга на АЦП вібрації, мВ. Межа ±1500']],
  },
  {
    name: 'Рішення', src: 'real', val: c => ['зелене', '', 'увага', 'стій'][c.m?.fw?.sev ?? 0] || 'зелене', bad: c => c.m?.fw?.sev >= 2,
    text: 'Це прошивка модуля: вона порахувала температуру, вібрацію й сама вирішує, чи будити водія.',
    rows: c => c.f ? [row('Температура', c.open ? 'обрив' : num(c.f.t, 1) + ' °C', c.open), row('Різниця на осі', c.lone ? '–' : `${num(Math.abs(c.ax.w[0].t - c.ax.w[1].t), 1)}° із ${num(c.cfg.dtWarn)}°`, !c.lone && Math.abs(c.ax.w[0].t - c.ax.w[1].t) >= c.cfg.dtWarn),
      row('Вібрація', `${num(c.f.rms, 2)} із ${num(c.cfg.vWarn, 1)} мм/с`, c.f.rms >= c.cfg.vWarn), row('Ударність (куртозис)', `${num(c.f.kurt, 1)} із ${num(c.cfg.kurt, 1)}`, c.f.kurt >= c.cfg.kurt),
      row('Частка високих частот', `${num(c.f.hf * 100)} із ${num(c.cfg.hf * 100)} %`, c.f.hf >= c.cfg.hf), row('Відхилення від звичного', c.f.ready ? `${num(c.f.z, 1)} із ${num(c.cfg.zWarn, 1)} σ` : `вчиться, ${c.f.n} із ${c.cfg.blMin} с`),
      row('Чекає, чи не випадок', `${num(c.ax.yMs / 1000)} із ${num(c.cfg.yMs / 1000)} с`, c.ax.yMs > 0), row('Каже', REASON[c.ax.reason] ?? c.ax.reason)] : [row('Модуль', 'вимкнений', true)],
    figs: [['dt', 'Різниця температур на осі, °C, за весь рейс']],
  },
  {
    name: 'Повітря', src: 'real', val: c => c.rssi ? num(c.rssi) + ' дБм' : 'тиша', bad: c => !c.rssi,
    text: 'Пакет зібрала й зашифрувала прошивка. Чи долетить він, рахує модель ефіру: час, накладання, втрати в кабелях зі специфікації й стіна кабіни (припущення).',
    rows: c => [row('Чути в кабіні', c.rssi ? num(c.rssi) + ' дБм' : 'ні', !c.rssi), row('Межа чутливості', num(Math.max(-104, -104 + app.s.air.jam)) + ' дБм', app.s.air.jam > 0), row('Повторів долетіло', `${c.heard} із ${c.sent}`)],
    html: c => `<div class="fig"><figcaption>Останній пакет модуля, ${c.raw.length / 2} байтів</figcaption><div class="m hex">${hex(c.raw)}</div>
      <div class="keys"><span><b class="m">54 42</b> видно всім: хто, номер</span><span style="background:#e3edf3">зашифровано</span><span class="hot">підпис</span></div></div>
      <div class="fig"><figcaption>Останні повтори, як їх почула кабіна</figcaption><div class="air">${c.log.map(l => `<i class="${l[5] ? '' : l[7] === 'window' ? 'nw' : 'no'}" title="${{window: 'приймач саме не слухав', busy: 'кабіна сама передавала', collision: 'два пакети наклались', weak: 'заслабкий сигнал', '': 'почула'}[l[7]]}"></i>`).join('')}</div>
      <div class="keys"><span><i></i>почула</span><span><i class="nw"></i>саме не слухала</span><span><i class="no"></i>накладання або слабкий сигнал</span></div></div>`,
  },
  {
    name: 'Кабіна', src: 'real', val: c => c.cab?.fw ? linkWord[c.unit?.link ?? 0] : 'вимкнена', bad: c => !c.cab?.fw || c.unit?.link !== 1,
    text: 'Екран малює справжня прошивка кабіни, тут її пікселі як є. Ручка й кнопка праворуч працюють так само, як на пристрої.',
    rows: c => c.cab?.fw ? [row('Модуль цього колеса', linkWord[c.unit.link], c.unit.link !== 1), row('Останній пакет', num(c.unit.ageMs / 1000, 1) + ' с тому'), row('Швидкість із GPS', c.cab.fw.kmh < 0 ? 'невідома' : num(c.cab.fw.kmh, 1) + ' км/год'),
      row('Супутників', c.cab.fw.sv), row('Напруга USB', num(c.cab.vbus, 2) + ' В', c.cab.vbus < 4.7), row('Пищав за рейс', num(c.cab.buzUs / 1e6, 1) + ' с')] : [row('Кабіна', 'без живлення', true)],
    figs: [['cabbig', 'Екран 480 × 320']],
  },
  {
    name: 'Сервер', src: 'real', val: c => c.cab?.fw ? `${c.cab.posts - c.cab.fails} запитів` : '–', bad: c => c.cab?.fails > 0 && !c.cab.reg,
    text: 'Кабіна говорить AT-командами з моделлю модема, а запит приймає ваш справжній сервер cab_ingest на цьому комп\'ютері. Затримки мережі й покриття вигадані.',
    rows: c => c.cab?.fw ? [row('Мережа', c.cab.reg ? 'є' : 'немає', !c.cab.reg), row('Сигнал LTE', num(app.s.lte.rsrp) + ' дБм'), row('Не дійшло', `${c.cab.fails} із ${c.cab.posts}`, c.cab.fails > 0), row('Чекають у пам\'яті', `тривог ${c.cab.fw.qA}, станів ${c.cab.fw.qS}`)] : [row('Кабіна', 'без живлення', true)],
    html: () => `<div class="fig"><figcaption>Розмова з модемом</figcaption><pre>${esc((app.at ?? []).slice(-10).map(([, x]) => x.length > 62 ? x.slice(0, 60) + '…' : x).join('\n'))}</pre></div>
      <div class="fig"><figcaption>Останній запит на сервер</figcaption><pre>${esc(lastPost())}</pre></div>`,
  },
];

const lastPost = () => {
  const e = app.events.findLast(e => e.kind === 'http');
  if (!e) return 'ще не було';
  const k = e.text.indexOf(' ');
  try { return `відповідь ${e.text.slice(0, k)}\n` + JSON.stringify(JSON.parse(e.text.slice(k + 1)), null, 1).slice(0, 1500); } catch { return e.text; }
};
function hex(h) {
  const b = h.match(/../g) ?? [], n = b.length, part = (a, z) => b.slice(a, z).join(' ');
  return n < 30 ? part(0, n) : `${part(0, 4)} <b>${part(4, 20)}</b> <i>${part(20, n - 8)}</i> <u>${part(n - 8, n)}</u>`;
}

function context(s) {
  const i = app.sel, m = moduleOf(s, i), cab = s.dev.cab, node = i < 4 ? 0 : s.truck.hitched + 1, st = s.air.links.find(l => l[0] === node && l[1] === 3);
  const log = (app.air ?? []).filter(l => l[1] === node && l[2] === 3), recent = log.slice(-40), f = fwWheel(s, i);
  const on = recent.length && s.t - recent.at(-1)[0] < 12 && recent.slice(-12).some(l => l[5]);
  return {w: s.wheels[i], sc: s.scope.ch >= 0 && s.scope.wheel === i ? s.scope : {}, m, f, ax: fwAxle(s, i), cfg: m?.fw?.cfg, cab, unit: i < 4 ? cab.fw?.tractor : cab.fw?.trailer, open: isOpen(s, i), lone: isOpen(s, i) || isOpen(s, i ^ 1),
    rssi: on ? st?.[4] : null, log: recent, sent: log.length, heard: log.filter(l => l[5]).length, raw: s.air.raw[i < 4 ? 'tractor' : `trailer${s.truck.hitched + 1}`] ?? ''};
}

function plot(id, ys, {min, max, unit, marks = [], xs, xlab}) {
  const c = $(id);
  if (!c) return;
  const k = devicePixelRatio, W = c.clientWidth, H = c.clientHeight, g = c.getContext('2d');
  if (c.width !== W * k) { c.width = W * k; c.height = H * k; }
  g.setTransform(k, 0, 0, k, 0, 0);
  g.clearRect(0, 0, W, H);
  const L = 44, B = 20, x = i => L + (xs ? (xs[i] - xs[0]) / Math.max(1, xs.at(-1) - xs[0]) : i / (ys.length - 1)) * (W - L - 6), y = v => 8 + (max - v) / (max - min) * (H - B - 12);
  g.font = '13px "Roboto Flex"';
  g.fillStyle = '#5b6870';
  g.strokeStyle = '#dbe3e8';
  g.lineWidth = 1;
  for (const v of [min, (min + max) / 2, max]) { g.beginPath(); g.moveTo(L, y(v)); g.lineTo(W, y(v)); g.stroke(); g.textAlign = 'right'; g.fillText(num(v, max < .1 ? 2 : max < 3 ? 1 : 0), L - 7, y(v) + 4); }
  g.textAlign = 'left';
  g.fillText(xlab[0], L, H - 3);
  g.textAlign = 'right';
  g.fillText(xlab[1], W - 4, H - 3);
  for (const [v, t] of marks) {
    if (v > max) continue;
    g.strokeStyle = '#121212';
    g.setLineDash([4, 4]);
    g.beginPath(); g.moveTo(L, y(v)); g.lineTo(W, y(v)); g.stroke();
    g.setLineDash([]);
    g.fillStyle = '#33434e';
    g.fillText(t, W - 4, y(v) - 5);
  }
  g.strokeStyle = '#0369a1';
  g.lineWidth = 2;
  g.lineJoin = 'round';
  g.beginPath();
  let up = true;
  ys.forEach((v, i) => { if (v == null) { up = true; return; } const yy = y(Math.min(max, Math.max(min, v))); up ? g.moveTo(x(i), yy) : g.lineTo(x(i), yy); up = false; });
  g.stroke();
}
const nice = v => [.01, .02, .05, .1, .2, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 1500].find(n => n >= v) ?? 1500;

let lastWave = 0;
function figures(s, c) {
  const now = performance.now();
  if (now - lastWave < 180) return;
  lastWave = now;
  if ($('g') && c.sc.g) { const m = nice(Math.max(...c.sc.g.map(v => Math.abs(v ?? 0))) * 1.05); plot('g', c.sc.g, {min: -m, max: m, xlab: ['0', '24 мс']}); }
  if ($('mv') && c.sc.mv) { const m = nice(Math.max(...c.sc.mv.map(Math.abs)) * 1.05); plot('mv', c.sc.mv, {min: -m, max: m, xlab: ['0', '24 мс']}); }
  if ($('dt')) {
    const slot = AXLES[axleOf(app.sel)].slot, h = app.hist.filter(p => p.fw.some(a => a.slot === slot)), d = h.map(p => { const a = p.fw.find(a => a.slot === slot); return a.open ? null : Math.abs(a.w[0][0] - a.w[1][0]); });
    if (d.length > 1) plot('dt', d, {min: 0, max: nice(Math.max(c.cfg?.dtWarn * 1.2 || 20, ...d)), marks: c.cfg ? [[c.cfg.dtWarn, 'Увага'], [c.cfg.dtCrit, 'Стій']] : [], xs: h.map(p => p.t), xlab: ['старт', 'зараз']});
  }
}

export function setupPath() {
  $('chain').innerHTML = LINKS.map((l, i) => `<li><button data-link="${i}"><b>${l.name}</b><span class="m"></span></button></li>`).join('');
  $('chain').onclick = e => { const b = e.target.closest('button'); if (b) { link = +b.dataset.link; drawn = ''; drawPath(app.s); } };
  $('paxle').onchange = e => select(+e.target.value + (app.sel & 1));
}

export function drawPath(s) {
  if (AXLES[axleOf(app.sel)].slot == null) return select(4 + (app.sel & 1));
  const c = context(s), l = LINKS[link];
  $('pname').textContent = wheelName(app.sel);
  $('paxle').value = axleOf(app.sel);
  document.querySelectorAll('#v-path .lr button').forEach(b => b.classList.toggle('on', +b.dataset.side === (app.sel & 1)));
  document.querySelectorAll('#chain button').forEach((b, i) => {
    b.classList.toggle('on', i === link);
    b.lastElementChild.textContent = LINKS[i].val(c);
    b.lastElementChild.className = 'm' + (LINKS[i].bad?.(c) ? ' bad' : '');
  });
  if (drawn !== String(link)) {
    drawn = String(link);
    $('detail').innerHTML = `<div><h3>${l.name}</h3><span class="src ${l.src}">${ORIGIN[l.src]}</span><p>${l.text}</p><div id="rows"></div></div><div id="figs">${(l.figs ?? []).map(f => fig(...f)).join('')}</div>`;
    app.onScreen = link === 5 ? src => { const t = $('cabbig'); if (!t) return; t.width = 480; t.height = 320; t.style.height = 'auto'; t.getContext('2d').drawImage(src, 0, 0); } : null;
    app.onScreen?.($('cab'));
    lastWave = 0;
  }
  $('rows').innerHTML = table(l.rows(c));
  if (l.html) { const h = l.html(c); if ($('figs').dataset.h !== h) { $('figs').innerHTML = h; $('figs').dataset.h = h; } }
  figures(s, c);
}
