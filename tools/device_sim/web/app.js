// «Дорога»: draws what device_sim reports and sends back what the user does. No physics or rules here.
import {drawEdit, setupEdit} from './edit.js';
import {drawPath, setupPath} from './path.js';
import {createRig} from './rig3d.js';

export const $ = id => document.getElementById(id);
export const num = (v, d = 0) => v == null || !isFinite(v) ? '–' : v.toFixed(d).replace('.', ',').replace('-', '−');
export const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
export const clock = t => {
  t = Math.max(0, Math.floor(t));
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
};
// One request at a time: two at once may arrive in the wrong order, and a button would come up before it went down
const line = [];
let sending = false;
export async function cmd(...lines) {
  line.push(...lines);
  if (sending) return;
  sending = true;
  while (line.length) await fetch('/cmd', {method: 'POST', body: line.splice(0).join('\n')}).catch(() => {});
  sending = false;
}

// Axles by the index of their left wheel. slot = the firmware's own axle number, null = no sensors there
export const AXLES = {
  0: {name: 'Тягач, вісь 1', code: 'T1', slot: 1},
  2: {name: 'Тягач, вісь 2', code: 'T2', slot: 2},
  4: {name: 'Причіп, вісь 1', code: 'P1', slot: null},
  6: {name: 'Причіп, вісь 2', code: 'P2', slot: 4},
  8: {name: 'Причіп, вісь 3', code: 'P3', slot: 5},
};
export const REASON = {
  TEMP_DELTA_HIGH: 'колесо гарячіше за сусіднє', TEMP_CRITICAL_BRAKE: 'колесо перегріте', ML_BEARING_IMPULSE: 'удари, схожі на підшипник',
  BASELINE_ZSCORE_DRIFT: 'вібрація не така, як завжди', VIB_SPIKE: 'сильна вібрація', SENSOR_WEAK_SIGNAL: 'датчик стуку мовчить',
  AXLE_TEMP_HIGH: 'уся вісь гарячіша за іншу', ALL_WHEELS_HOT: 'усі колеса гарячі',
  POTHOLE_GUARD: 'яма, не рахується', COBBLESTONE_FILTERED: 'бруківка, не рахується', NORMAL: 'усе гаразд',
};

export const app = {s: null, sel: 7, hist: [], events: [], road: null, view: 'road', prefs: {}};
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
const over = $('over'), labels = {}, spots = {};
// Radio paths in truck metres: from the antenna up and over to the cab device
const CAB = [.5, .06, 2.1];
const AIR = {
  0: [[2.52, .52, 2.2], [1.6, .3, 3.9], CAB],
  1: [[3.03, .98, 2], [2.2, 1.6, 6.4], CAB],
  2: [[3.03, .98, 2], [2.2, 1.6, 6.4], CAB],
  9: [[5, 7.5, 2], [2.5, 5, 6.5], CAB], // from a truck in the next lane
};
const onArc = (k, u) => AIR[k][0].map((a, i) => (1 - u) * (1 - u) * a + 2 * u * (1 - u) * AIR[k][1][i] + u * u * AIR[k][2][i]);
const arcs = {};
for (const k in AIR) arcs[k] = el('path', {fill: 'none', stroke: '#0369a1', 'stroke-width': 2, 'stroke-dasharray': '2 7', 'stroke-linecap': 'round'}, over);
for (let i = 0; i < 10; i++) {
  const b = document.createElement('button');
  b.className = 'tag';
  b.setAttribute('aria-label', wheelName(i));
  b.title = wheelName(i);
  b.innerHTML = `<small>${i & 1 ? 'П' : 'Л'}</small><span class="m">–</span>`;
  b.onclick = () => select(i);
  $('tags').append(b);
  labels[i] = b;
}
let rig = null, placed = '';
createRig($('truck'), {
  onPick: w => select(w),
  onHover: w => Object.entries(labels).forEach(([i, b]) => b.classList.toggle('hov', +i === w)),
  onTurn: () => { if (!$('turn').hidden) { $('turn').hidden = true; store('turned', 1); } },
  onDraw: place,
}).then(r => {
  rig = r;
  app.rig = r;
  $('rig').classList.toggle('flat', !r);
  $('turn').hidden = !r || !!store('turned');
  if (matchMedia('(pointer: coarse)').matches) $('turn').textContent = 'Тягни, щоб крутити. Два пальці наближають.';
  $('no3d').hidden = !!r;
  if (r) { r.look(app.sel, true); if (app.s) drawRig(app.s); }
});
// Labels and radio paths follow the truck as it turns
function place(now) {
  const W = $('rig').clientWidth, H = $('rig').clientHeight, narrow = innerWidth <= 980;
  const high = !narrow && app.sel > 4 && app.sel & 1; // seen from the right, the trailer axles would hide behind the panel
  if (placed !== `${W}|${H}|${high}`) { placed = `${W}|${H}|${high}`; over.setAttribute('viewBox', `0 0 ${W} ${H}`); rig.frame(narrow ? [.5, .54] : [.55, high ? .38 : .43], narrow ? 1.06 : .9); $('rig').classList.add('ready'); return; }
  const back = rig.away(), taken = [], insp = narrow ? null : $('insp').getBoundingClientRect(), box = $('rig').getBoundingClientRect();
  const order = rig.wheels.map(w => {
    const [x, y, z] = rig.project([w.x + (w.i >= 4 ? back : 0), w.side * 1.78, 0]);
    return {i: w.i, x, y, z: z - (w.i === app.sel ? 1e4 : 0) - (w.i === alarmed ? 5e3 : 0)};
  }).sort((a, b) => a.z - b.z);
  for (const o of order) {
    const covered = taken.some(t => Math.abs(t.x - o.x) < 50 && Math.abs(t.y - o.y) < 25) || insp && o.x + box.left < insp.right + 8 && o.y + box.top > insp.top - 16;
    if (!covered) taken.push(o);
    labels[o.i].classList.toggle('off', covered || rig.gone(o.i));
    labels[o.i].style.transform = `translate(${o.x.toFixed(1)}px,${o.y.toFixed(1)}px) translate(-50%,-50%)`;
  }
  for (const k in arcs) {
    if (arcs[k].getAttribute('visibility') === 'hidden') continue;
    let d = '';
    for (let i = 0; i <= 20; i++) { const [x, y] = rig.project(onArc(k, i / 20)); d += `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`; }
    arcs[k].setAttribute('d', d);
  }
  fly(now);
}
const lostText = el('text', {'font-size': 14, fill: '#0b4a70', opacity: 0}, over);
lostText.textContent = 'цей пакет загубився';

export function select(w) {
  app.sel = w;
  if (AXLES[axleOf(w)].slot != null) cmd(`watch ${w}`);
  store('wheel', w);
  $('insp').dataset.key = '';
  rig?.look(w);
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
  const ours = b.from === 0 || b.from - 1 === s.truck.hitched, arc = ours ? b.from : 9;
  if (!rig || calm.matches || app.view !== 'road' || flights.filter(f => f.arc === arc).length > 4) return;
  const n = b.ok ? el('rect', {x: -20, y: -20, width: 10, height: 10, fill: ours ? '#0369a1' : '#5b6870'}, over)
    : el('path', {d: 'M-7-7L7 7M7-7L-7 7', stroke: '#dc2626', 'stroke-width': 3.5, opacity: 0}, over);
  flights.push({arc, n, ok: b.ok, t0: performance.now(), ours});
}
function fly(now) {
  for (let i = flights.length - 1; i >= 0; i--) {
    const f = flights[i], k = (now - f.t0) / 1100, end = f.ok ? 1 : .55;
    if (k > (f.ok ? 1 : 2.2)) { f.n.remove(); flights.splice(i, 1); continue; }
    const [x, y] = rig.project(onArc(f.arc, Math.min(k, end)));
    if (f.ok) { f.n.setAttribute('x', x - 5); f.n.setAttribute('y', y - 5); }
    else {
      f.n.setAttribute('transform', `translate(${x} ${y})`);
      f.n.setAttribute('opacity', k > end ? 1 : 0);
      if (k > end && f.ours) { lostAt = now; const left = x > $('rig').clientWidth - 170; // no room on the right
        lostText.setAttribute('text-anchor', left ? 'end' : 'start'); lostText.setAttribute('x', x + (left ? -14 : 14)); lostText.setAttribute('y', y + 5); }
    }
  }
  lostText.setAttribute('opacity', now - lostAt < 900 && lostAt ? 1 : 0);
}

let alarmed = -1;
function drawRig(s) {
  arcs[0].setAttribute('visibility', s.dev.tractor.on ? 'visible' : 'hidden');
  arcs[1].setAttribute('visibility', s.truck.hitched >= 0 ? 'visible' : 'hidden');
  arcs[2].setAttribute('visibility', 'hidden');
  arcs[9].setAttribute('visibility', s.truck.foreign && s.truck.hitched !== 1 ? 'visible' : 'hidden');
  alarmed = alarmWheel(s);
  const sev = s.dev.cab.fw?.sev ?? 0;
  s.wheels.forEach((w, i) => {
    const gone = i >= 4 && s.truck.hitched < 0, b = labels[i], m = b.querySelector('.m');
    m.textContent = AXLES[axleOf(i)].slot == null || gone ? '–' : temp(s, i);
    m.className = 'm' + (alarmed !== i ? '' : sev >= 3 ? ' stop' : ' warn');
    b.classList.toggle('on', i === app.sel);
  });
  rig?.set({sel: app.sel, alarm: alarmed, alarmCol: sev >= 3 ? [.86, .15, .15, 1] : [.85, .47, .02, 1], speed: s.paused && !s.slow ? 0 : s.truck.kmh / 3.6, trailer: s.truck.hitched >= 0 ? 1 : 0,
    heat: s.wheels.map(w => Math.min(1, Math.max(0, (w.disc - 70) / 260))), lift: s.wheels.map(w => w.lift),
    // drawn a dozen times larger than life, or nobody would see it
    shake: s.wheels.map((_, i) => s.paused && !s.slow || calm.matches ? 0 : Math.min(.045, Math.max(0, (fwWheel(s, i)?.rms ?? 0) - 1.1) * .014))});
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
    : a.slot == null ? `${disc}. Це лінивець: датчиків на ньому немає, система його не бачить.`
    : `${disc}, датчик бачить <span class="m">${temp(s, i)}</span>. ${i & 1 ? 'Ліве' : 'Праве'} поруч: <span class="m">${temp(s, i ^ 1)}</span>`;
  document.querySelectorAll('#fault button').forEach(b => b.classList.toggle('on', b.dataset.f === fault));
  drawVib(s, i, w, a);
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
  if (fault === 'bearing') { slider('st', w.bearing * 100); $('sv').textContent = w.bearing < .35 ? 'перші ямки' : w.bearing < .7 ? 'помітний' : w.bearing < .9 ? 'сильний' : 'розвалюється'; }
  if (fault === 'cut') document.querySelectorAll('[data-cut]').forEach(b => b.classList.toggle('on', !!(b.dataset.cut === 'tccut' ? w.tcCut : w.knockCut)));
}
// What the knock sensor of this wheel hears right now, and what the firmware makes of it
let waveAt = 0;
function drawVib(s, i, w, a) {
  const me = fwWheel(s, i), by = fwWheel(s, i ^ 1), sc = s.scope, off = a.slot == null || !me;
  $('vib').hidden = off;
  if (off) return;
  $('vibv').innerHTML = w.knockCut ? '<span class="hot">дріт обірвано, датчик мовчить</span>'
    : `<span class="m">${num(me.rms, 1)}</span> мм/с, ${i & 1 ? 'ліве' : 'праве'} поруч <span class="m">${num(by.rms, 1)}</span>`;
  if (performance.now() - waveAt < 160 || sc.wheel !== i || !sc.mv) return;
  waveAt = performance.now();
  const c = $('wave'), k = devicePixelRatio, W = c.clientWidth, H = c.clientHeight, g = c.getContext('2d'), v = sc.mv.map(x => x / (sc.mvg || 64)), top = Math.max(...v.map(Math.abs)), max = top > 11 ? 24 : top > 5.5 ? 12 : 6;
  if (c.width !== Math.round(W * k)) { c.width = Math.round(W * k); c.height = Math.round(H * k); }
  g.setTransform(k, 0, 0, k, 0, 0);
  g.clearRect(0, 0, W, H);
  g.strokeStyle = '#8ea1ad'; g.lineWidth = 1;
  g.beginPath(); g.moveTo(0, H / 2 + .5); g.lineTo(W, H / 2 + .5); g.stroke();
  g.strokeStyle = '#121212'; g.lineWidth = 1.5; g.lineJoin = 'round';
  g.beginPath();
  v.forEach((y, n) => g.lineTo(n / (v.length - 1) * W, H / 2 - y / max * (H / 2 - 2)));
  g.stroke();
  $('wavev').textContent = `24 мс, висота ±${max} g`;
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
  if (f === 'bearing' && !w.bearing) off.push(`wheel ${i} bearing 0.8`);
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

// The knob and the button under the screen. They do what a finger does: down is down until it comes up
let handAt = -1e9, turned = 0, clicks = 0;
function turnKnob(n) {
  handAt = performance.now();
  if (!clicks) queueMicrotask(() => { cmd(`cab knob ${clicks}`); clicks = 0; });
  clicks += n;
  turned += n;
  $('mark').style.transform = `rotate(${turned * 12}deg)`; // 30 clicks a turn, as on the real encoder
}
document.querySelectorAll('[data-knob]').forEach(b => b.onclick = () => turnKnob(+b.dataset.knob));
function holdable(b, what, wait) {
  let down = false, sent = false, timer = 0;
  const start = () => { sent = true; handAt = performance.now(); b.classList.add('held'); cmd(`cab hold ${what}`); };
  const press = () => { if (down) return; down = true; sent = false; if (wait) timer = setTimeout(start, wait); else start(); };
  const release = (tap = true) => {
    if (!down) return;
    down = false;
    clearTimeout(timer);
    b.classList.remove('held');
    handAt = performance.now();
    if (sent) cmd(`cab release ${what}`);
    else if (tap) cmd(what === 'knob' ? 'cab press 120' : 'cab button 120');
  };
  b.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (!e.repeat) press(); } });
  b.addEventListener('keyup', e => { if (e.key === 'Enter' || e.key === ' ') release(); });
  b.addEventListener('blur', () => release(false));
  b.addEventListener('contextmenu', e => e.preventDefault());
  return {press, release, sent: () => sent};
}
{
  const side = $('side'), h = holdable(side, 'button', 0);
  side.onpointerdown = e => { if (e.button) return; side.setPointerCapture(e.pointerId); h.press(); };
  side.onpointerup = side.onpointercancel = () => h.release();

  // Dragging around the knob turns it, staying on the spot presses it
  const dial = $('dial'), d = holdable(dial, 'knob', 320);
  let from = null, turning = false, rest = 0;
  const angle = e => { const r = dial.getBoundingClientRect(); return Math.atan2(e.clientY - r.top - r.height / 2, e.clientX - r.left - r.width / 2) * 180 / Math.PI; };
  dial.onpointerdown = e => { if (e.button) return; dial.setPointerCapture(e.pointerId); from = [e.clientX, e.clientY, angle(e)]; turning = false; rest = 0; d.press(); };
  dial.onpointermove = e => {
    if (!from || d.sent()) return;
    if (!turning && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 6) { turning = true; d.release(false); }
    if (!turning) return;
    const a = angle(e);
    rest += (a - from[2] + 540) % 360 - 180;
    from[2] = a;
    const n = Math.trunc(rest / 15);
    if (n) { turnKnob(n); rest -= n * 15; }
  };
  dial.onpointerup = dial.onpointercancel = () => { from = null; d.release(); };
  dial.addEventListener('keydown', e => { const n = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1}[e.key]; if (n) { e.preventDefault(); turnKnob(n); } });
  let roll = 0;
  dial.addEventListener('wheel', e => {
    if (!e.cancelable) return; // the page already scrolls with this roll, it began above the knob
    e.preventDefault();
    if (Math.abs(e.deltaY) >= 50) return turnKnob(Math.sign(e.deltaY)); // one notch of a mouse
    roll += e.deltaY;
    const k = Math.trunc(roll / 28);
    if (k) { turnKnob(k); roll -= k * 28; }
  }, {passive: false});
}
const SCR = {none: 0, main: 1, red: 2, menu: 3, trailer: 4, about: 5, service: 6, tractor: 7, axles: 8, self: 12};
let cabSel = -1;
function drawCab(s) {
  const c = s.dev.cab, f = c.fw, dark = !f || c.bl < .01;
  $('dim').style.opacity = dark ? 1 : .5 * (1 - Math.sqrt(c.bl));
  $('tip').innerHTML = !c.on || !f ? 'Кабіна без живлення.'
    : f.off ? `Екран погас: фура стоїть понад 5 хвилин. Перший рух лише будить його.`
    : dark ? 'Прилад вмикається.'
    : f.screen === SCR.red ? (f.acked ? 'Крути ручку, щоб побачити схему. Кнопка відкриває меню.' : `Натисни ручку: «почув», і ${f.held ? '«Стій» згасне' : 'звук замовкне'}.`)
    : f.screen === SCR.menu ? (f.cur === 6 ? 'Тримай ручку 3 секунди, щоб зайти в сервіс.' : 'Крути й натискай ручку. Кнопка повертає назад.')
    : f.screen === SCR.trailer || f.screen === SCR.service || f.screen === SCR.tractor ? 'Крути й натискай ручку. Кнопка повертає назад.'
    : f.screen === SCR.axles ? 'Натисни ручку, щоб змінити схему осей. Кнопка повертає назад.'
    : f.screen === SCR.self ? 'Самоперевірка закриється сама за 4 секунди.'
    : f.screen === SCR.none ? 'Прилад не налаштовано. Натисни кнопку.'
    : f.screen !== SCR.main ? 'Кнопка повертає назад.'
    : f.prompt && f.sel < 0 && (f.sev < 2 || f.held) ? 'Крути ручку, щоб вибрати «Так» чи «Ні», тоді натисни.'
    : f.sel >= 0 ? (f.pin ? 'Колесо закріплено на хвилину. Кнопка знімає вибір.' : 'Натисни ручку, щоб закріпити колесо. Кнопка знімає вибір.')
    : 'Крути ручку, щоб вибрати колесо. Кнопка відкриває меню.';
  // The driver walks the wheels with the knob: the truck shows the same one
  const w = f && f.sel >= 0 ? (f.sel < 8 ? f.sel : f.sel - 4) : -1;
  if (w !== cabSel) { cabSel = w; if (w >= 0 && w < 10 && performance.now() - handAt < 2500) select(w); }
}
let buzUs = 0;
const buzzing = s => { // ten times faster than life the pattern is a blur, so the page beats it out itself
  const f = s.dev.cab.fw, on = s.dev.cab.buz || s.dev.cab.buzUs > buzUs && buzUs > 0;
  buzUs = s.dev.cab.buzUs;
  if (s.paused && !s.slow) return false;
  return s.speed > 1 && !s.slow && f?.sev >= 3 && !f.acked && !f.held ? performance.now() % 600 < 250 : on;
};

// Who keeps the alarm on when the numbers are already below the limits, and for how long
function keeps(s, ax, calmMs) {
  const f = s.dev.cab.fw, red = f.sev >= 3, wait = red && !f.acked ? 'кабіна триматиме «Стій», доки водій не натисне «почув»' : '';
  if (f.held) return red ? ` Модуль уже спокійний, але ${wait}.` : ' Кабіна нагадує «Перевір підшипник» до кінця рейсу або до команди relearn.';
  if (!(red ? ax.r : ax.y)) return ''; // the next packet will tell the cab
  const calm = red ? ax.rCalm : ax.yCalm; // near a limit the signs come and go every second or two
  if (calm < 5000) return ` Модуль зніме тривогу, коли ознак не буде ${num(calmMs / 1000)} с поспіль.`;
  // A parked wheel says nothing about its bearing, so there the module counts more slowly
  const slow = s.truck.kmh < 5 && !/TEMP|HOT/.test(f.reason);
  return ` Ознаки зникли. Модуль зніме тривогу ${slow ? 'не раніше ніж ' : ''}через ${num(Math.ceil((calmMs - calm) / 1000))} с${wait && `, а ${wait}`}.`;
}
function drawWhy(s) {
  const hot = alarmWheel(s), i = hot >= 0 ? hot : app.sel, a = AXLES[axleOf(i)], ax = fwAxle(s, i), m = moduleOf(s, i), c = m?.fw?.cfg, sev = s.dev.cab.fw?.sev ?? 0;
  $('whyh').textContent = sev >= 3 ? 'Чому «Стій»' : sev >= 2 ? 'Чому «Увага»' : 'Чому тривоги немає';
  let p = '', bar = false, vib = '', lim;
  if (!m) p = 'Причіп відчеплено, рахувати нічого.';
  else if (!m.fw) p = `Модуль без живлення: ${num(m.vin, 1)} В.`;
  else if (!ax) p = `${a.name}: датчиків немає, прошивка цієї осі не знає.`;
  else {
    const [l, r] = ax.w, d = l.t - r.t, open = isOpen(s, i) || isOpen(s, i ^ 1), why = hot >= 0 ? s.dev.cab.fw.reason : ax.reason;
    // The other axle of the same module; the hotter the wheels, the larger the gap the firmware allows
    const mean = x => (x.w[0].t + x.w[1].t) / 2, other = m.fw.axles.find(x => x !== ax && !(x.flags & 0x30));
    const need = (base, cool) => base + c.gapK * Math.max(0, cool - c.gapFrom), cool = Math.min(l.t, r.t), top = Math.max(l.t, r.t);
    const gap = other ? mean(ax) - mean(other) : 0, heat = /TEMP|HOT/.test(why), alarm = hot >= 0;
    if (open) p = `${a.name}: термопара обірвана, різницю рахувати ні з чим.`;
    else if (alarm ? !heat : s.wheels[i].bearing > 0 && Math.abs(d) < 8) {
      // Vibration: the firmware needs hits, high pitch and a quieter partner, or a level this wheel never had
      const v = ax.w[i & 1], o = ax.w[(i & 1) ^ 1], ratio = v.rms / Math.max(.05, o.rms), rows = [
        ['Удари', num(v.kurt, 1), num(c.kurt, 1), v.kurt >= c.kurt], ['Високі частоти', num(v.hf * 100) + ' %', num(c.hf * 100) + ' %', v.hf >= c.hf],
        ['Проти сусіднього', '×' + num(ratio, 1), '×' + num(c.brgRatio, 2), ratio >= c.brgRatio], ['Проти звичного', v.ready ? num(v.z, 1) + ' σ' : 'вчиться', num(c.zWarn, 1) + ' σ', v.ready && v.z >= c.zWarn]];
      const left = Math.max(0, (c.yMs - ax.yMs) / 1000), yes = rows[2][3] && (rows[0][3] && rows[1][3] || rows[3][3]);
      p = `${wheelName(i)}: ${sev >= 2 || yes ? REASON[why === 'NORMAL' ? 'ML_BEARING_IMPULSE' : why] ?? why
        : s.truck.kmh < 5 ? 'фура стоїть, вібрації немає' : !v.ready && !rows[0][3] ? `модуль ще вчиться, ${v.n} зі ${c.blMin} с руху` : 'для тривоги бракує ознак'}.`;
      if (sev < 2 && yes) p += ` Ще ${num(left)} с, і буде «Увага».`;
      vib = `<table class="rule">${rows.map(([n, x, lim, ok]) => `<tr class="${ok ? 'yes' : ''}"><td>${n}</td><td class="m">${x}</td><td>${ok ? 'понад' : 'треба'} ${lim}</td></tr>`).join('')}</table>`;
    } else {
      bar = true;
      const axle = why === 'AXLE_TEMP_HIGH' || !alarm && gap > 5 && gap / need(c.axWarn, mean(other)) > Math.abs(d) / need(c.dtWarn, cool);
      const even = why === 'ALL_WHEELS_HOT' || !alarm && !axle && top > .7 * c.tCrit && Math.abs(d) < need(c.dtWarn, cool) / 2;
      if (even) {
        lim = [top, c.evWarn, c.evCrit, 80];
        p = `${a.name}: гаряче, <span class="m">${num(top)}°</span>, але інші колеса теж. Так буває на спуску.`;
      } else if (axle) {
        lim = [gap, need(c.axWarn, mean(other)), need(c.axCrit, mean(other)), 0];
        p = `${a.name}: обидва колеса гарячіші за іншу вісь на <span class="m">${num(gap)}°</span>.`;
        if (sev < 3 && gap >= lim[2] && top < c.tCrit) p += ` «Стій» буде, коли колесо нагріється до ${num(c.tCrit)}°.`;
      } else {
        lim = [Math.abs(d), need(c.dtWarn, cool), need(c.dtCrit, cool), 0];
        p = `${a.name}: ${Math.abs(d) < 1.5 ? 'обидва боки однакові' : (d > 0 ? 'ліве' : 'праве') + ` гарячіше на <span class="m">${num(Math.abs(d), 1)}°</span>`}.`;
        if (sev >= 3 && Math.abs(d) < lim[2] && top >= c.tCrit) p += ` Понад ${num(c.tCrit)}° для «Стій» досить і такої різниці.`;
      }
      if (sev < 2 && ax.yMs > 0) p += ` Ще ${num(Math.max(0, (c.yMs - ax.yMs) / 1000))} с, і буде «Увага».`;
      else if (sev < 2 && !l.ready) p += ` Модуль ще вчиться: ${l.n} зі ${c.blMin} с руху.`;
    }
    if (alarm) p += keeps(s, ax, c.calmMs);
    if (bar) {
      const box = $('whybar');
      box.hidden = false; // hidden, it has no width
      const [v, warn, crit, from] = lim, W = box.clientWidth, max = Math.max(40, crit * 1.15), x = v => Math.max(0, Math.min(W, (v - from) / (max - from) * W));
      box.innerHTML = `<svg role="img" aria-label="${num(v)} градусів, межі ${num(warn)} і ${num(crit)}"><rect width="${W}" height="10" fill="#e4eaee"/><rect width="${x(v)}" height="10" fill="${v >= crit ? '#dc2626' : v >= warn ? '#d97706' : '#5b6870'}"/><path d="M${x(warn)} -4V16M${x(crit)} -4V16" stroke="#121212" stroke-width="2"/><text y="32">Увага ${num(warn)}°</text><text y="32">Стій ${num(crit)}°</text></svg>`;
      // Each word stands under its mark. Close marks push the words apart, the ends of the bar hold them inside
      const [a, b] = box.querySelectorAll('text'), [la, lb] = [a, b].map(t => t.getComputedTextLength());
      const mid = Math.max(la + 4, Math.min(W - lb - 4, (x(warn) + x(crit)) / 2));
      a.setAttribute('x', Math.max(0, Math.min(mid - 4 - la, x(warn) - la / 2)));
      b.setAttribute('x', Math.min(W - lb, Math.max(mid + 4, x(crit) - lb / 2)));
    }
  }
  $('whyp').innerHTML = p;
  if (vib) $('whybar').innerHTML = vib;
  $('whybar').hidden = !bar && !vib;
}

const hm = t => new Date(t).toLocaleTimeString('uk', {hour: '2-digit', minute: '2-digit'});
async function pollDispatcher() {
  try {
    const d = await (await fetch('/dispatcher')).json();
    if ('sent' in d) { // in Docker: what the panel shows is behind a login
      $('disp').textContent = d.refused ? `Панель не приймає дані (${d.refused}), кабіна надсилає їх знову.` : d.sent ? `Прийнято записів: ${d.sent}.` : 'Ще нічого: модем шукає мережу.';
      setTimeout(pollDispatcher, 1500);
      return;
    }
    const v = d.fleet.vehicles[0], a = d.alerts.alerts?.[0];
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
$('restart').onclick = async e => {
  const b = e.currentTarget;
  b.disabled = true;
  const r = await fetch('/restart', {method: 'POST'}).catch(() => null);
  b.disabled = false;
  b.textContent = r?.ok ? 'Новий рейс' : 'Панель не відповідає, спробуй ще раз';
};

const ICON = {pause: 'M3 2h4v12H3zM9 2h4v12H9z', play: 'M4 2l10 6-10 6z'};
function drawTransport(s) {
  $('clk').textContent = clock(s.t);
  $('pause').firstElementChild.firstElementChild.setAttribute('d', s.paused ? ICON.play : ICON.pause);
  $('pause').setAttribute('aria-label', s.paused ? 'Далі' : 'Пауза');
  document.querySelectorAll('[data-speed]').forEach(b => b.classList.toggle('on', +b.dataset.speed === s.speed));
  $('lag').textContent = s.slow ? 'час ×1, поки керуєш екраном' : !s.paused && s.reached < s.speed * .85 ? `встигає ×${num(s.reached)}` : '';
  $('drive').textContent = s.truck.drive ? 'Зупинитись' : 'Їхати';
  $('engine').textContent = s.truck.eng || s.truck.crank ? 'Заглушити' : 'Завести';
}

// ---- Loop ------------------------------------------------------------------------------------------
document.querySelectorAll('[data-view]').forEach(b => b.onclick = () => show(b.dataset.view));
export function show(v) {
  app.view = v;
  document.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  for (const k of ['road', 'path', 'edit']) $(`v-${k}`).hidden = k !== v;
  app.rig?.show(v === 'road');
  history.replaceState(null, '', v === 'road' ? '#' : '#' + v);
  if (app.s) render();
}
function render() {
  const s = app.s;
  drawCab(s);
  if (app.view === 'road') { drawRig(s); drawInsp(s); }
  if (app.view === 'path') drawPath(s);
  if (app.view === 'edit') drawEdit();
  drawWhy(s);
  drawBreaks(s);
  drawRoad(s);
  drawTransport(s);
  sound(buzzing(s));
}
async function load() {
  const t = await (await fetch('/trip')).json();
  app.hist = t.history;
  app.events = t.events;
  app.road = t.road.segs ? t.road : null;
  $('displink').href = t.panel;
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
app.sel = Math.min(9, Math.max(0, +(store('wheel') ?? app.sel)));
setupPath();
setupEdit();
if (['path', 'edit'].includes(location.hash.slice(1))) show(location.hash.slice(1));
connect();
pollDispatcher();
