// «Монтаж»: the same trip again with one thing changed, compared with what happened.
import {$, AXLES, app, axleOf, clock, esc, num, posAt, posWord} from './app.js';

const WAS = '#0369a1', NEW = '#c2410c';
let result = null, key = '';
const slot = () => AXLES[axleOf(app.sel)].slot ?? 3;
const axle = () => Object.keys(AXLES).find(k => AXLES[k].slot === slot());
const series = h => h.filter(p => p.fw.some(a => a.slot === slot())).map(p => {
  const a = p.fw.find(a => a.slot === slot());
  return {t: p.t, d: a.open ? null : Math.abs(a.w[0][0] - a.w[1][0]), disc: Math.max(p.disc[+axle()], p.disc[+axle() + 1])};
});
const first = (events, lvl) => events.find(e => e.kind === 'sev' && e.src === 'cab' && +e.text[0] >= lvl)?.t ?? null;
const peak = s => s.reduce((m, p) => Math.max(m, p.d ?? 0), 0);

export function setupEdit() {
  const paint = () => {
    for (const id of ['ewarn', 'epos']) $(id).style.setProperty('--p', ($(id).value - $(id).min) / ($(id).max - $(id).min) * 100 + '%');
    $('ewarnv').textContent = $('ewarn').value + '°';
    $('eposv').textContent = posWord($('epos').value / 100);
  };
  $('ewarn').oninput = $('epos').oninput = paint;
  paint();
  $('ego').onclick = run;
  $('eplot').onpointermove = hover;
  $('eplot').onpointerleave = () => $('eplot').querySelector('.tip')?.remove();
}

async function run() {
  const b = $('ego'), w = +axle();
  b.disabled = true;
  b.textContent = 'Проганяю';
  $('everdict').textContent = '';
  const body = {warn: +$('ewarn').value, pos: $('epos').value / 100, cf: +$('ecf').value, wheels: [w, w + 1]};
  try {
    const r = await fetch('/replay', {method: 'POST', body: JSON.stringify(body)}), rd = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const {done, value} = await rd.read();
      if (done) break;
      buf += dec.decode(value, {stream: true});
      for (let n; (n = buf.indexOf('\n')) >= 0; buf = buf.slice(n + 1)) {
        const m = JSON.parse(buf.slice(0, n));
        if (m.progress) b.textContent = `Проганяю, ${num(m.progress * 100)} %`;
        if (m.error) $('everdict').textContent = m.error;
        if (m.hist) result = {...m, slot: slot(), until: m.hist.at(-1)?.t ?? 0};
      }
    }
  } catch { $('everdict').textContent = 'Не вийшло прогнати: симулятор не відповідає.'; }
  b.disabled = false;
  b.textContent = 'Прогнати';
  key = '';
  drawEdit();
}

function verdict(a, b) {
  if (a == null && b == null) return 'Ні тоді, ні тепер водій нічого б не дізнався.';
  if (a == null) return `Тепер водій дізнався б на ${clock(b)}. У цій поїздці система мовчала.`;
  if (b == null) return `Тепер водій не дізнався б зовсім. У цій поїздці він побачив «Увагу» на ${clock(a)}.`;
  const d = Math.round(a - b);
  return Math.abs(d) < 5 ? `Різниці немає: водій дізнався б тоді ж, на ${clock(b)}.` : `Водій дізнався б на ${clock(Math.abs(d))} ${d > 0 ? 'раніше' : 'пізніше'}: на ${clock(b)}, а не на ${clock(a)}.`;
}

let scale = null;
export function drawEdit() {
  const was = series(app.hist), ok = result && result.slot === slot(), now = ok ? series(result.hist) : [];
  const k = [was.length, now.length, slot(), $('eplot').clientWidth].join();
  if (k === key || $('eplot').querySelector('.tip')) return;
  key = k;
  const W = $('eplot').clientWidth, H = $('eplot').clientHeight, end = Math.max(60, ok ? result.until : 0, was.at(-1)?.t ?? 0), top = Math.max(30, Math.ceil(Math.max(peak(was), peak(now)) / 10) * 10 + 5);
  const x = t => 48 + t / end * (W - 64), y = v => 14 + (top - v) / top * (H - 44);
  scale = {x, y, end, was, now, W};
  const line = (s, c) => { let up = true, d = ''; for (const p of s) { if (p.d == null) { up = true; continue; } d += `${up ? 'M' : 'L'}${x(p.t).toFixed(1)} ${y(p.d).toFixed(1)}`; up = false; } return `<path d="${d}" fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round"/>`; };
  let g = '';
  for (let v = 0; v <= top; v += top > 60 ? 20 : 10) g += `<path d="M48 ${y(v)}H${W - 16}" stroke="#dbe3e8"/><text x="40" y="${y(v) + 4}" text-anchor="end">${v}°</text>`;
  for (let i = 0; i <= 4; i++) g += `<text x="${x(end * i / 4)}" y="${H - 8}" text-anchor="${i === 4 ? 'end' : i ? 'middle' : 'start'}">${clock(end * i / 4)}</text>`;
  const wa = first(app.events, 2), wb = ok ? first(result.events, 2) : null;
  const mark = (t, c) => t == null ? '' : `<path d="M${x(t)} 14V${H - 30}" stroke="${c}" stroke-width="2" stroke-dasharray="4 4"/>`;
  $('eplot').innerHTML = `<svg role="img" aria-label="Різниця температур на осі за рейс">${g}${mark(wa, WAS)}${mark(wb, NEW)}${line(was, WAS)}${line(now, NEW)}</svg>`;
  $('elegend').innerHTML = `<span>Різниця температур, ${AXLES[axle()].name.toLowerCase()}</span><span><i style="background:${WAS}"></i>як було</span>${ok ? `<span><i style="background:${NEW}"></i>зі змінами</span>` : ''}<span>Пунктир: водій побачив «Увагу»</span>`;
  if (!ok) { $('etable').innerHTML = ''; if (!$('ego').disabled) $('everdict').textContent = was.length > 6 ? '' : 'Поїздка щойно почалась. Прокатайся кілька хвилин і повертайся.'; return; }
  $('everdict').textContent = verdict(wa, wb);
  const sa = first(app.events, 3), sb = first(result.events, 3), t = v => v == null ? 'ні' : `${clock(v)}`;
  $('etable').innerHTML = `<tr><th></th><th>Як було</th><th>Зі змінами</th></tr><tr><td>«Увага»</td><td class="m">${t(wa)}</td><td class="m">${t(wb)}</td></tr><tr><td>«Стій»</td><td class="m">${t(sa)}</td><td class="m">${t(sb)}</td></tr><tr><td>Найбільша різниця</td><td class="m">${num(peak(was), 1)}°</td><td class="m">${num(peak(now), 1)}°</td></tr>`;
}

function hover(e) {
  if (!scale || !scale.was.length) return;
  const r = $('eplot').getBoundingClientRect(), t = (e.clientX - r.left - 48) / (scale.W - 64) * scale.end, near = s => s.reduce((a, p) => Math.abs(p.t - t) < Math.abs((a?.t ?? 1e9) - t) ? p : a, null);
  const a = near(scale.was), b = near(scale.now);
  let tip = $('eplot').querySelector('.tip');
  if (!tip) { tip = document.createElement('div'); tip.className = 'tip'; $('eplot').append(tip); }
  tip.innerHTML = `${clock(a.t)}, ${num(posAt(a.t) / 1000, 1)} км<br>як було: ${num(a.d, 1)}°, диск ${num(a.disc)}°${b ? `<br>зі змінами: ${num(b.d, 1)}°` : ''}`;
  const px = scale.x(a.t);
  tip.style.left = (px > scale.W - 200 ? px - tip.offsetWidth - 12 : px + 12) + 'px';
  tip.style.top = '20px';
}
