// «Дорога»: draws what device_sim reports and sends back what the user does. No physics or rules here.
import {drawEdit, setupEdit} from './edit.js';
import {drawPath, setupPath} from './path.js';

export const $ = id => document.getElementById(id);
export const num = (v, d = 0) => v == null || !isFinite(v) ? '–' : v.toFixed(d).replace('.', ',').replace('-', '−');
export const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
export const clock = t => {
  t = Math.max(0, Math.floor(t));
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
};
export const cmd = (...lines) => fetch('/cmd', {method: 'POST', body: lines.join('\n')}).catch(() => {});

// Axles by the index of their left wheel. slot = the firmware's own axle number, null = no sensors there
export const AXLES = {
  0: {name: 'Тягач, вісь 1', code: 'T1', slot: 1, at: [502, 430], lab: [470, 494], r: .92},
  2: {name: 'Тягач, вісь 2', code: 'T2', slot: 2, at: [714, 508], lab: [764, 584], r: 1},
  4: {name: 'Причіп, вісь 1', code: 'P1', slot: 3, at: [1070, 641], lab: [1040, 712], r: 1.05},
  6: {name: 'Причіп, вісь 2', code: 'P2', slot: null, at: [1158, 675], lab: [1130, 746], r: 1.05},
  8: {name: 'Причіп, вісь 3', code: 'P3', slot: 5, at: [1247, 709], lab: [1222, 780], r: 1.05},
};
const RIGHT = [104, -86]; // from a left wheel to the right one of the same axle, in picture units
export const REASON = {
  TEMP_DELTA_HIGH: 'колесо гарячіше за сусіднє', TEMP_CRITICAL_BRAKE: 'колесо перегріте', ML_BEARING_IMPULSE: 'удари, схожі на підшипник',
  BASELINE_ZSCORE_DRIFT: 'вібрація не така, як завжди', VIB_SPIKE: 'сильна вібрація', SENSOR_WEAK_SIGNAL: 'датчик стуку мовчить',
  AXLE_TEMP_HIGH: 'уся вісь гарячіша за іншу', ALL_WHEELS_HOT: 'усі колеса гарячі',
  POTHOLE_GUARD: 'яма, не рахується', COBBLESTONE_FILTERED: 'бруківка, не рахується', NORMAL: 'усе гаразд',
};

export const app = {s: null, sel: 5, hist: [], events: [], road: null, view: 'road', prefs: {}};
export const axleOf = w => w & ~1;
export const wheelName = w => `${AXLES[axleOf(w)].name}, ${w & 1 ? 'праве' : 'ліве'}`;
export const codeName = c => {
  const w = Object.entries(AXLES).find(([, a]) => a.code === c?.slice(0, 2));
  return w ? wheelName(+w[0] + (c.endsWith('R') ? 1 : 0)) : c;
};
export const moduleOf = (s, w) => w < 4 ? s.dev.tractor : s.truck.hitched >= 0 ? s.dev[`trailer${s.truck.hitched + 1}`] : null;
export const fwAxle = (s, w) => moduleOf(s, w)?.fw?.axles.find(a => a.slot === AXLES[axleOf(w)].slot);
export const fwWheel = (s, w) => fwAxle(s, w)?.w[w & 1];
export const isOpen = (s, w) => !fwAxle(s, w) || !!(fwAxle(s, w).flags & (w & 1 ? 0x20 : 0x10)); // the firmware's own flag; it stores 25 °C instead
export const temp = (s, w) => isOpen(s, w) ? '–' : num(fwWheel(s, w)?.t) + '°';
export const ORIGIN = {real: 'справжній код', calc: 'пораховано зі схеми', guess: 'припущення'};
const store = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };

export function posAt(t) {
  const h = app.hist;
  if (app.s && (!h.length || t >= h[h.length - 1].t)) return app.s.truck.pos;
  let i = h.findIndex(p => p.t >= t);
  if (i <= 0) return h[0]?.pos ?? 0;
  const a = h[i - 1], b = h[i];
  return a.pos + (b.pos - a.pos) * (t - a.t) / Math.max(.001, b.t - a.t);
}

// ---- The rig ---------------------------------------------------------------------------------------
const svgns = 'http://www.w3.org/2000/svg';
const el = (tag, attrs, parent) => {
  const n = document.createElementNS(svgns, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  parent?.append(n);
  return n;
};
const over = $('over'), glow = {}, labels = {};
const arcs = {
  1: el('path', {d: 'M1165 548C1130 250 900 90 560 262'}, over),
  2: el('path', {d: 'M1165 548C1130 250 900 90 560 262'}, over),
  0: el('path', {d: 'M690 395C690 330 625 280 566 268'}, over),
  9: el('path', {d: 'M1580 330C1400 40 900 20 560 262'}, over), // from a truck in the next lane
};
for (const k in arcs) for (const [a, v] of Object.entries({fill: 'none', stroke: '#0369a1', 'stroke-width': 2.5, 'stroke-dasharray': '3 9', 'stroke-linecap': 'round'})) arcs[k].setAttribute(a, v);
for (const k in AXLES) {
  const a = AXLES[k], i = +k;
  for (const side of [1, 0]) {
    const x = a.at[0] + side * RIGHT[0], y = a.at[1] + side * RIGHT[1], r = a.r * (side ? .85 : 1);
    glow[i + side] = {heat: el('ellipse', {cx: x, cy: y, rx: 17 * r, ry: 21 * r, fill: '#c2410c', opacity: 0}, over),
      ring: el('ellipse', {cx: x + 3, cy: y + 1, rx: 37 * r, ry: 42 * r, fill: 'none', stroke: '#121212', 'stroke-width': 3, opacity: 0}, over)};
  }
  const d = document.createElement('div');
  d.className = 'ax';
  d.style.left = a.lab[0] / 16 + '%';
  d.style.top = a.lab[1] / 9 + '%';
  d.innerHTML = [0, 1].map(s => `<button data-w="${i + s}" aria-label="${wheelName(i + s)}"><small>${s ? 'П' : 'Л'}</small><span class="m">–</span></button>`).join('');
  $('rig').append(d);
  d.querySelectorAll('button').forEach(b => { labels[b.dataset.w] = b; b.onclick = () => select(+b.dataset.w); });
}
const lostText = el('text', {'font-size': 21, fill: '#0b4a70', opacity: 0}, over);
lostText.textContent = 'цей пакет загубився';

export function select(w) {
  app.sel = w;
  if (AXLES[axleOf(w)].slot != null) cmd(`watch ${w}`);
  store('wheel', w);
  $('insp').dataset.key = '';
  if (app.s) render();
}

// Packets in flight. One square is one burst: it arrives if at least one of its repeats was heard
const flights = [], bursts = new Map(), calm = matchMedia('(prefers-reduced-motion: reduce)');
let lostAt = 0;
function feedAir(s) {
  for (const [t, from, to, burst, , ok] of s.air.log) {
    if (to !== 3) continue;
    const k = `${from}|${burst}`, b = bursts.get(k) ?? {from, ok: false, sent: false};
    b.t = t;
    b.ok ||= !!ok;
    bursts.set(k, b);
  }
  for (const [k, b] of bursts) {
    if (!b.sent && (b.ok || s.t - b.t > .5)) { b.sent = true; launch(s, b); }
    if (s.t - b.t > 3) bursts.delete(k);
  }
}
function launch(s, b) {
  const ours = b.from === 0 || b.from - 1 === s.truck.hitched, arc = arcs[ours ? b.from : 9];
  if (calm.matches || app.view !== 'road' || flights.filter(f => f.arc === arc).length > 4) return;
  const len = arc.getTotalLength(), n = b.ok ? el('rect', {width: 14, height: 14, fill: ours ? '#0369a1' : '#5b6870'}, over)
    : el('path', {d: 'M-8-8L8 8M8-8L-8 8', stroke: '#dc2626', 'stroke-width': 4, opacity: 0}, over);
  flights.push({arc, len, n, ok: b.ok, t0: performance.now(), ours});
}
function fly(now) {
  for (let i = flights.length - 1; i >= 0; i--) {
    const f = flights[i], k = (now - f.t0) / 1100, end = f.ok ? 1 : .55;
    if (k > (f.ok ? 1 : 2.2)) { f.n.remove(); flights.splice(i, 1); continue; }
    const p = f.arc.getPointAtLength(f.len * Math.min(k, end));
    if (f.ok) { f.n.setAttribute('x', p.x - 7); f.n.setAttribute('y', p.y - 7); }
    else {
      f.n.setAttribute('transform', `translate(${p.x} ${p.y})`);
      f.n.setAttribute('opacity', k > end ? 1 : 0);
      if (k > end && f.ours) { lostAt = now; lostText.setAttribute('x', p.x + 22); lostText.setAttribute('y', p.y + 2); }
    }
  }
  lostText.setAttribute('opacity', now - lostAt < 900 && lostAt ? 1 : 0);
  requestAnimationFrame(fly);
}
requestAnimationFrame(fly);

function drawRig(s) {
  arcs[0].setAttribute('visibility', s.dev.tractor.on ? 'visible' : 'hidden');
  arcs[1].setAttribute('visibility', s.truck.hitched >= 0 ? 'visible' : 'hidden');
  arcs[2].setAttribute('visibility', 'hidden');
  arcs[9].setAttribute('visibility', s.truck.foreign && s.truck.hitched !== 1 ? 'visible' : 'hidden');
  s.wheels.forEach((w, i) => {
    const gone = i >= 4 && s.truck.hitched < 0;
    glow[i].heat.setAttribute('opacity', gone ? 0 : Math.min(.9, Math.max(0, (w.disc - 70) / 260)));
    glow[i].ring.setAttribute('opacity', i === app.sel ? 1 : 0);
    const b = labels[i], sev = alarmWheel(s) === i ? s.dev.cab.fw?.sev ?? 0 : 0;
    b.querySelector('.m').textContent = AXLES[axleOf(i)].slot == null || gone ? '–' : temp(s, i);
    b.classList.toggle('on', i === app.sel);
    b.querySelector('.m').className = 'm' + (sev >= 3 ? ' stop' : sev >= 2 ? ' warn' : '');
  });
}
export const alarmWheel = s => {
  const c = s.dev.cab.fw?.wheel, k = Object.keys(AXLES).find(k => AXLES[k].code === c?.slice(0, 2));
  return k == null || !(s.dev.cab.fw.sev >= 2) ? -1 : +k + (c.endsWith('R') ? 1 : 0);
};

// ---- Inspector -------------------------------------------------------------------------------------
const slider = (id, v) => { const n = $(id); if (document.activeElement !== n || !n.matches(':active')) n.value = v; n.style.setProperty('--p', (n.value - n.min) / (n.max - n.min) * 100 + '%'); };
export const posWord = p => p < .2 ? 'на супорті' : p < .4 ? 'біля супорта' : p < .65 ? 'на цапфі' : p < .85 ? 'між цапфою й балкою' : 'на балці моста';
const faultOf = w => w.knockCut || w.tcCut ? 'cut' : w.bearing > 0 ? 'bearing' : w.stuck > 0 ? 'stuck' : 'ok';

function drawInsp(s) {
  const i = app.sel, w = s.wheels[i], a = AXLES[axleOf(i)], fault = app.fault ?? faultOf(w);
  $('wname').textContent = a.name;
  document.querySelectorAll('.lr button').forEach(b => b.classList.toggle('on', +b.dataset.side === (i & 1)));
  const disc = `Диск <span class="m${w.disc > 120 ? ' hot' : ''}">${num(w.disc)}°</span>`;
  $('wtemp').innerHTML = i >= 4 && s.truck.hitched < 0 ? 'Причіп відчеплено.'
    : a.slot == null ? `${disc}. Датчиків на цій осі немає, система її не бачить.`
    : `${disc}, датчик бачить <span class="m">${temp(s, i)}</span>. ${i & 1 ? 'Ліве' : 'Праве'} поруч: <span class="m">${temp(s, i ^ 1)}</span>`;
  document.querySelectorAll('#fault button').forEach(b => b.classList.toggle('on', b.dataset.f === fault));
  $('posrow').hidden = a.slot == null;
  slider('pos', w.pos * 100);
  $('posv').textContent = posWord(w.pos);
  const key = `${i}|${fault}`;
  if ($('insp').dataset.key !== key) {
    $('insp').dataset.key = key;
    $('fctl').innerHTML = fault === 'stuck' ? '<label class="sl"><span class="row"><span>Як сильно клинить</span><span id="sv"></span></span><input type="range" id="st" min="2" max="100"></label>'
      : fault === 'bearing' ? '<label class="sl"><span class="row"><span>Знос підшипника</span><span id="sv"></span></span><input type="range" id="st" min="5" max="100"></label>'
      : fault === 'cut' ? '<div class="seg two"><button data-cut="knockcut">Дріт датчика стуку</button><button data-cut="tccut">Термопара</button></div>' : '';
    if ($('st')) $('st').oninput = e => cmd(`wheel ${app.sel} ${fault} ${(e.target.value / 100).toFixed(2)}`);
    document.querySelectorAll('[data-cut]').forEach(b => b.onclick = () => cmd(`wheel ${app.sel} ${b.dataset.cut} ${b.classList.contains('on') ? 0 : 1}`));
  }
  if (fault === 'stuck') { slider('st', w.stuck * 100); $('sv').textContent = `${num(w.stuck * 100)} %, ${num(w.dragW / 1000, 1)} кВт тепла`; }
  if (fault === 'bearing') { slider('st', w.bearing * 100); $('sv').textContent = w.bearing < .35 ? 'ледь чутно' : w.bearing < .7 ? 'помітний' : 'от-от розвалиться'; }
  if (fault === 'cut') document.querySelectorAll('[data-cut]').forEach(b => b.classList.toggle('on', !!(b.dataset.cut === 'tccut' ? w.tcCut : w.knockCut)));
}
$('fault').onclick = e => {
  const f = e.target.dataset?.f, i = app.sel;
  if (!f) return;
  const w = app.s.wheels[i];
  app.fault = f;
  setTimeout(() => app.fault = null, 400);
  const off = [];
  if (w.stuck && f !== 'stuck') off.push(`wheel ${i} stuck 0`);
  if (w.bearing && f !== 'bearing') off.push(`wheel ${i} bearing 0`);
  if (w.knockCut && f !== 'cut') off.push(`wheel ${i} knockcut 0`);
  if (w.tcCut && f !== 'cut') off.push(`wheel ${i} tccut 0`);
  if (f === 'stuck' && !w.stuck) off.push(`wheel ${i} stuck 0.4`);
  if (f === 'bearing' && !w.bearing) off.push(`wheel ${i} bearing 0.6`);
  if (f === 'cut' && !w.knockCut && !w.tcCut) off.push(`wheel ${i} knockcut 1`);
  if (off.length) cmd(...off);
};
$('pos').oninput = e => cmd(`wheel ${app.sel} pos ${(e.target.value / 100).toFixed(2)}`, `wheel ${app.sel ^ 1} pos ${(e.target.value / 100).toFixed(2)}`);
document.querySelectorAll('.lr button').forEach(b => b.onclick = () => select(axleOf(app.sel) + +b.dataset.side));

// ---- Dock ------------------------------------------------------------------------------------------
const cab = $('cab').getContext('2d'), img = cab.createImageData(480, 320);
let screenBusy = false, screenAgain = false;
async function loadScreen() {
  if (screenBusy) { screenAgain = true; return; }
  screenBusy = true;
  try {
    const px = new Uint16Array(await (await fetch('/screen')).arrayBuffer());
    for (let i = 0, o = 0; i < px.length; i++, o += 4) {
      const v = px[i];
      img.data[o] = (v >> 11) * 255 / 31; img.data[o + 1] = (v >> 5 & 63) * 255 / 63; img.data[o + 2] = (v & 31) * 255 / 31; img.data[o + 3] = 255;
    }
    if (px.length) cab.putImageData(img, 0, 0);
    app.onScreen?.($('cab'));
  } catch { /* the page says so when the stream breaks */ }
  screenBusy = false;
  if (screenAgain) { screenAgain = false; loadScreen(); }
}

let audio = null, beep = null;
function sound(on) {
  if (!audio) return;
  if (on && !beep) { beep = audio.createOscillator(); const g = audio.createGain(); g.gain.value = .05; beep.type = 'square'; beep.frequency.value = 2700; beep.connect(g).connect(audio.destination); beep.start(); }
  if (!on && beep) { beep.stop(); beep = null; }
}
$('sound').onclick = () => {
  if (audio) { sound(false); audio.close(); audio = null; } else audio = new AudioContext();
  $('sound').textContent = audio ? 'Звук увімкнено' : 'Звук вимкнено';
  $('sound').setAttribute('aria-pressed', !!audio);
};
document.querySelectorAll('[data-knob]').forEach(b => b.onclick = () => cmd(`cab knob ${b.dataset.knob}`));
document.querySelectorAll('[data-press]').forEach(b => {
  let t = 0;
  const up = () => { if (t) cmd(`cab ${b.dataset.press} ${performance.now() - t > 600 ? (b.dataset.press === 'press' ? 3300 : 5300) : 120}`); t = 0; };
  b.onpointerdown = () => t = performance.now();
  b.onpointerup = up;
  b.onkeydown = e => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) t = performance.now(); };
  b.onkeyup = e => { if (e.key === 'Enter' || e.key === ' ') up(); };
});

function drawWhy(s) {
  const hot = alarmWheel(s), i = hot >= 0 ? hot : app.sel, a = AXLES[axleOf(i)], ax = fwAxle(s, i), m = moduleOf(s, i), c = m?.fw?.cfg, sev = s.dev.cab.fw?.sev ?? 0;
  $('whyh').textContent = sev >= 3 ? 'Чому «Стій»' : sev >= 2 ? 'Чому «Увага»' : 'Чому тривоги немає';
  let p = '', bar = false;
  if (!m) p = 'Причіп відчеплено, рахувати нічого.';
  else if (!m.fw) p = `Модуль без живлення: ${num(m.vin, 1)} В.`;
  else if (!ax) p = `${a.name}: датчиків немає, прошивка цієї осі не знає.`;
  else {
    const [l, r] = ax.w, d = l.t - r.t, open = isOpen(s, i) || isOpen(s, i ^ 1), why = ax.reason;
    if (open) p = `${a.name}: термопара обірвана, різницю рахувати ні з чим.`;
    else if (hot >= 0 && !/TEMP/.test(why) && why !== 'NORMAL') p = `${wheelName(i)}: ${REASON[why] ?? why}.`;
    else {
      bar = true;
      p = `${a.name}: ${Math.abs(d) < 1.5 ? 'обидва боки однакові' : (d > 0 ? 'ліве' : 'праве') + ` гарячіше на <span class="m">${num(Math.abs(d), 1)}°</span>`}.`;
      if (sev < 2 && ax.yMs > 0) p += ` Ще ${num(Math.max(0, (c.yMs - ax.yMs) / 1000))} с, і буде «Увага».`;
      else if (sev < 2 && !l.ready) p += ` Модуль ще вчиться: ${l.n} зі ${c.blMin} с руху.`;
    }
    if (bar) {
      const max = Math.max(40, c.dtCrit * 1.15), x = v => Math.min(288, v / max * 288), v = Math.abs(d);
      $('whybar').innerHTML = `<svg viewBox="0 0 288 34" role="img" aria-label="${num(v)} градусів, межі ${num(c.dtWarn)} і ${num(c.dtCrit)}"><rect width="288" height="10" fill="#e4eaee"/><rect width="${x(v)}" height="10" fill="${v >= c.dtCrit ? '#dc2626' : v >= c.dtWarn ? '#d97706' : '#5b6870'}"/><path d="M${x(c.dtWarn)} -4V16M${x(c.dtCrit)} -4V16" stroke="#121212" stroke-width="2"/><text x="${x(c.dtWarn)}" y="32" text-anchor="middle">Увага ${num(c.dtWarn)}°</text><text x="${x(c.dtCrit)}" y="32" text-anchor="middle">Стій ${num(c.dtCrit)}°</text></svg>`;
    }
  }
  $('whyp').innerHTML = p;
  $('whybar').hidden = !bar;
}

const hm = t => new Date(t).toLocaleTimeString('uk', {hour: '2-digit', minute: '2-digit'});
async function pollDispatcher() {
  try {
    const d = await (await fetch('/dispatcher')).json(), v = d.fleet.vehicles[0], a = d.alerts.alerts?.[0];
    app.dispatch = d;
    const place = r => r?.lat ? `, ${num(r.kmh)}\u00a0км/год` : '';
    $('disp').innerHTML = !v || !v.total_records ? '<span class="s">Ще нічого: модем шукає мережу.</span>'
      : a ? `${esc(codeName(a.wheel ?? a.wheel_code) ?? '')}: ${a.severity >= 3 ? 'стій' : 'увага'}, ${REASON[a.reason] ?? esc(a.reason ?? '')}.<br><time>${hm(a.t ?? a.ts_utc ?? a.rec_utc ?? v.last_rec_utc)}${place(a)}</time>`
      : `Тривог немає.<br><span class="s">Записів ${v.total_records}, останній о ${hm(v.last_rec_utc)}${place(v)}</span>`;
  } catch { $('disp').innerHTML = '<span class="s">Сервер не відповідає.</span>'; }
  setTimeout(pollDispatcher, 1500);
}

const BREAKS = [
  ['BLE причепа', s => s.air.cut ? ['антену обірвано', 1] : ['працює'], s => `ble cut ${s.air.cut ? 0 : 1}`],
  ['Глушилка поруч', s => s.air.jam > 0 ? ['глушить', 1] : ['немає'], s => `ble jam ${s.air.jam > 0 ? 0 : 55}`],
  ['Чужа фура поруч', s => s.truck.hitched === 1 ? ['це вже наш причіп'] : s.truck.foreign ? ['їде поруч', 1] : ['немає'], s => `foreign ${s.truck.foreign ? 'off' : 'on'}`],
  ['LTE', s => s.lte.off ? ['немає', 1] : s.dev.cab.reg ? ['працює'] : [s.lte.rsrp < -122 ? 'тут немає покриття' : 'шукає мережу'], s => `lte ${s.lte.off ? 'on' : 'off'}`],
  ['GPS', s => s.lte.gnssOff ? ['немає', 1] : s.dev.cab.fix ? ['працює'] : ['шукає супутники'], s => `gnss ${s.lte.gnssOff ? 'on' : 'off'}`],
  ['Живлення 24 В', s => s.batCut ? ['зникло', 1] : s.batSag > 0 ? [`просіло до ${num(s.bat, 1)} В`, 1] : [`${num(s.bat, 1)} В`],
    s => s.batCut ? ['bat cut 0', 'bat sag 0'] : s.batSag > 0 ? ['bat cut 1'] : ['bat sag 14']],
  ['Причіп', s => s.truck.hitched < 0 ? ['відчеплено', 1] : [`TL_00${s.truck.hitched + 1}`],
    s => s.truck.kmh > 1 ? null : s.truck.hitched === 0 ? 'hitch none' : s.truck.hitched < 0 ? (app.prefs.next === 2 ? 'hitch 2' : 'hitch 1') : 'hitch none'],
];
$('breaks').innerHTML = BREAKS.map(([n], i) => `<button data-b="${i}"><span>${n}</span><em></em></button>`).join('');
$('breaks').onclick = e => {
  const b = e.target.closest('button');
  if (!b) return;
  const c = BREAKS[b.dataset.b][2](app.s);
  if (c == null) { b.querySelector('em').textContent = 'спершу зупинись'; app.hold = [b.dataset.b, Date.now() + 1500]; return; }
  if (c === 'hitch none') app.prefs.next = app.s.truck.hitched === 0 ? 2 : 1;
  cmd(...[c].flat());
};
function drawBreaks(s) {
  document.querySelectorAll('#breaks em').forEach((em, i) => {
    if (app.hold && app.hold[0] == i && Date.now() < app.hold[1]) return;
    const [t, bad] = BREAKS[i][1](s);
    em.textContent = t;
    em.className = bad ? 'bad' : '';
  });
}

// ---- Road ------------------------------------------------------------------------------------------
const SPAN = 44000, HERE = .56;
let roadKey = '';
function elevation(m) {
  const g = app.road.segs;
  let a = 0, b = g.length - 1;
  while (a < b) { const c = (a + b + 1) >> 1; g[c][0] <= m ? a = c : b = c - 1; }
  return g[a][5] + Math.min(m - g[a][0], g[a][1]) * g[a][2];
}
function pinsFor() {
  const out = [], word = {stuck: 'заклинило', bearing: 'підшипник', knockcut: 'обрив дроту', tccut: 'обрив термопари'};
  for (const e of app.events) {
    let m;
    if (e.kind === 'cmd' && (m = e.text.match(/^wheel (\d+) (stuck|bearing|knockcut|tccut) ([\d.]+)/))) {
      const last = out.findLast(p => p.w === m[1] && p.k === m[2]);
      if (+m[3] > 0 && (!last || last.off)) out.push({t: e.t, text: word[m[2]], w: m[1], k: m[2]});
      else if (last && +m[3] === 0) last.off = true;
    } else if (e.kind === 'sev' && e.src === 'cab') {
      const v = +e.text[0];
      if (v >= 2) out.push({t: e.t, text: v >= 3 ? 'водій бачить «Стій»' : 'водій бачить «Увага»', c: v >= 3 ? 'r' : 'w'});
    } else if (e.kind === 'link' && e.text === '3') out.push({t: e.t, text: 'причіп мовчить', c: 'w'});
  }
  return out;
}
function drawRoad(s) {
  if (!app.road) return;
  const W = $('roadsvg').clientWidth, H = $('roadsvg').clientHeight, pos = s.truck.pos, from = Math.max(-2000, pos - SPAN * HERE);
  const key = [Math.round(pos / SPAN * W * 2), W, app.events.length, app.road.segs.length].join();
  if (key === roadKey) return;
  roadKey = key;
  const x = m => (m - from) / SPAN * W, step = SPAN / 240, pts = [];
  let lo = 1e9, hi = -1e9;
  for (let m = from; m <= from + SPAN + step; m += step) { const e = elevation(Math.max(0, m)); pts.push([m, e]); lo = Math.min(lo, e); hi = Math.max(hi, e); }
  const range = Math.max(170, hi - lo), y = e => 60 + (hi - e) / range * (H < 190 ? 24 : 54);
  const path = p => p.map(([m, e], i) => `${i ? 'L' : 'M'}${x(m).toFixed(1)} ${y(e).toFixed(1)}`).join('');
  const past = pts.filter(p => p[0] <= pos), next = [[pos, elevation(pos)], ...pts.filter(p => p[0] > pos)];
  past.push([pos, elevation(pos)]);
  $('roadsvg').setAttribute('viewBox', `0 0 ${W} ${H}`);
  $('roadsvg').innerHTML = `<path d="${path(pts)}L${W} ${H}L0 ${H}Z" fill="#1f2a32"/><path d="${path(past)}" stroke="#fff" stroke-width="3" fill="none"/><path d="${path(next)}" stroke="#8fa3af" stroke-width="3" stroke-dasharray="8 7" fill="none"/>`;
  // the lowest point of the profile under a label, so that white text never lands on the sky
  const under = (px, half) => Math.max(...pts.filter(([m]) => Math.abs(x(m) - px) <= half).map(([, e]) => y(e))) + 8;
  let html = '';
  for (let k = Math.ceil(from / 10000); k * 10000 < from + SPAN; k++) {
    const m = k * 10000;
    if (m < 0 || Math.abs(x(m) - x(pos)) < 130) continue;
    html += `<div class="km" style="left:${x(m)}px;top:${under(x(m), 28)}px">${k * 10} км</div>`;
  }
  html += `<div class="km me" style="left:${x(pos)}px;top:${under(x(pos), 72)}px">${num(pos / 1000, 1)} км, ${num(s.truck.kmh)} км/год</div>`;
  const ahead = app.road.segs.find(g => g[0] > pos + 200 && g[0] < pos + SPAN * (1 - HERE) && (g[2] < -.03 || g[4] === 1 || g[4] === 2));
  if (ahead && x(ahead[0]) - x(pos) > 120) html += `<div class="km" style="transform:none;left:${x(ahead[0])}px;top:${under(x(ahead[0]) + 40, 45) + 18}px">${ahead[4] === 1 ? 'бруківка' : ahead[4] === 2 ? 'затор' : `спуск ${num(-ahead[2] * 100)} %`}</div>`;
  let right = 1e9;
  for (const p of pinsFor().reverse()) {
    const m = posAt(p.t), px = x(m);
    if (px < 0) break;
    const room = right - px;
    if (room < 14) continue;
    html += `<div class="pin ${p.c ?? ''}" style="left:${px}px;top:${y(elevation(m))}px;${room < 150 ? 'padding:0;' : ''}">${room < 150 ? '' : `<span><b>${num(m / 1000, 1)} км</b><br>${p.text}</span>`}</div>`;
    right = px;
  }
  $('pins').innerHTML = html;
}
document.querySelectorAll('[data-road]').forEach(b => b.onclick = () => cmd(`road ${b.dataset.road}`));
document.querySelectorAll('[data-speed]').forEach(b => b.onclick = () => cmd(`speed ${b.dataset.speed}`, 'pause 0'));
$('pause').onclick = () => cmd(`pause ${app.s?.paused ? 0 : 1}`);
$('drive').onclick = () => cmd(`drive ${app.s?.truck.drive ? 'off' : 'on'}`);
$('engine').onclick = () => cmd(app.s?.truck.eng ? 'ign off' : 'engine on');
$('restart').onclick = async () => { await fetch('/restart', {method: 'POST'}); };

const ICON = {pause: 'M3 2h4v12H3zM9 2h4v12H9z', play: 'M4 2l10 6-10 6z'};
function drawTransport(s) {
  $('clk').textContent = clock(s.t);
  $('pause').firstElementChild.firstElementChild.setAttribute('d', s.paused ? ICON.play : ICON.pause);
  $('pause').setAttribute('aria-label', s.paused ? 'Далі' : 'Пауза');
  document.querySelectorAll('[data-speed]').forEach(b => b.classList.toggle('on', +b.dataset.speed === s.speed));
  $('lag').textContent = !s.paused && s.reached < s.speed * .85 ? `встигає ×${num(s.reached)}` : '';
  $('drive').textContent = s.truck.drive ? 'Зупинитись' : 'Їхати';
  $('engine').textContent = s.truck.eng || s.truck.crank ? 'Заглушити' : 'Завести';
}

// ---- Firmware variant ------------------------------------------------------------------------------
const FIXES = [
  ['Модем перезапускається кожні 10 секунд', 'Без виправлення LTE і GPS не працюють зовсім.'],
  ['Вібрація читається з нулями', 'Рівень занижений, а «ударність» завищена майже до порога.'],
  ['Швидкість губиться', 'Кабіна часом каже модулям «швидкість невідома».'],
  ['Черга на сервер застрягає', 'Після 4 хвилин без LTE звичайні записи більше не доходять, лише тривоги.'],
];
$('fw').onclick = () => { $('fwbox').hidden = !$('fwbox').hidden; $('fw').setAttribute('aria-expanded', !$('fwbox').hidden); };
$('fwbox').innerHTML = `<h2>Яка прошивка в модулях і кабіні</h2><div class="seg two"><button data-fw="original">Як у репозиторії</button><button data-fw="fixed">З ${FIXES.length} виправленнями</button></div>
<ul>${FIXES.map(([a, b]) => `<li><b>${a}.</b> ${b}</li>`).join('')}</ul><p>Перемикання перезавантажує всі пристрої. Самі виправлення лежать у <span class="m">tools/device_sim/fixes</span>, прошивку вони не змінюють.</p>`;
$('fwbox').onclick = e => { const f = e.target.dataset?.fw; if (f) cmd(`fw ${f}`); };

// ---- Loop ------------------------------------------------------------------------------------------
document.querySelectorAll('[data-view]').forEach(b => b.onclick = () => show(b.dataset.view));
export function show(v) {
  app.view = v;
  document.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  for (const k of ['road', 'path', 'edit']) $(`v-${k}`).hidden = k !== v;
  history.replaceState(null, '', v === 'road' ? '#' : '#' + v);
  if (app.s) render();
}
function render() {
  const s = app.s;
  if (app.view === 'road') { drawRig(s); drawInsp(s); }
  if (app.view === 'path') drawPath(s);
  if (app.view === 'edit') drawEdit();
  drawWhy(s);
  drawBreaks(s);
  drawRoad(s);
  drawTransport(s);
  sound(!!s.dev.cab.buz);
  $('fw').textContent = s.fixed ? 'Прошивка: з виправленнями' : 'Прошивка: як у репозиторії';
  document.querySelectorAll('[data-fw]').forEach(b => b.classList.toggle('on', (b.dataset.fw === 'fixed') === !!s.fixed));
}
async function load() {
  const t = await (await fetch('/trip')).json();
  app.hist = t.history;
  app.events = t.events;
  app.road = t.road.segs ? t.road : null;
  $('displink').href = `http://127.0.0.1:${t.ingest}`;
  roadKey = '';
  if (AXLES[axleOf(app.sel)].slot != null) cmd(`watch ${app.sel}`);
}
function connect() {
  const es = new EventSource('/events');
  es.onopen = () => { $('dead').hidden = true; load(); };
  es.onerror = () => { $('dead').hidden = false; };
  es.addEventListener('state', e => {
    app.s = JSON.parse(e.data);
    feedAir(app.s);
    app.air = [...(app.air ?? []), ...app.s.air.log].slice(-600);
    app.at = [...(app.at ?? []), ...app.s.at.filter(([, x]) => !/CGNSS|\+CSQ/.test(x))].slice(-40); // the GNSS poll would drown the rest
    render();
  });
  es.addEventListener('screen', loadScreen);
  es.addEventListener('road', e => { app.road = JSON.parse(e.data); roadKey = ''; });
  es.addEventListener('hist', e => app.hist.push(JSON.parse(e.data)));
  es.addEventListener('log', e => app.events.push(JSON.parse(e.data)));
  es.addEventListener('restart', () => { app.air = []; app.at = []; bursts.clear(); load(); });
}
app.sel = Math.min(9, Math.max(0, +(store('wheel') ?? 5)));
setupPath();
setupEdit();
if (['path', 'edit'].includes(location.hash.slice(1))) show(location.hash.slice(1));
connect();
pollDispatcher();
