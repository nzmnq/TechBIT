// The truck in 3D: turns, zooms, shows which wheel is meant. Knows nothing about the simulation itself.
const VERT = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos; layout(location=1) in vec2 aMat; layout(location=2) in vec3 aNor;
uniform mat4 uView, uModel; uniform float uGrow;
out vec3 vPos, vNor, vLoc; flat out int vMat; out float vSky;
void main(){
  vec3 p = aPos / 1800.;
  vLoc = p;
  vec4 w = uModel * vec4(p, 1.);
  vPos = w.xyz; vNor = mat3(uModel) * aNor; vMat = int(aMat.x + .5); vSky = aMat.y / 255.;
  gl_Position = uView * w;
}`;
const LIGHT = `#version 300 es
precision highp float;
in vec3 vPos, vNor, vLoc; flat in int vMat; in float vSky;
uniform vec3 uEye, uKey; uniform vec4 uMat[96]; uniform float uHeat, uAlpha, uSolids;
out vec4 o;
vec3 tone(vec3 c){ c *= 1.08; c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14); return pow(clamp(c, 0., 1.), vec3(1. / 2.2)); }
// A bright room: pale sky, darker floor, one large lamp
vec3 room(vec3 r, float rough){
  vec3 c = mix(vec3(.20, .24, .27), vec3(.92, .97, 1.02), smoothstep(-.35 - rough * .4, .55 + rough * .4, r.z));
  return c + vec3(1.9, 1.85, 1.75) * smoothstep(.80 - .5 * rough, .97, dot(r, uKey)) * (1. - .75 * rough);
}`;
const SOLID = LIGHT + `
void main(){
  vec4 a = uMat[vMat * 2], b = uMat[vMat * 2 + 1];
  vec3 n = normalize(vNor), v = normalize(uEye - vPos);
  if (dot(n, v) < 0.) n = -n;
  float metal = a.w, rough = b.x, glow = b.y, nv = max(dot(n, v), 0.), nl = max(dot(n, uKey), 0.);
  vec3 sky = mix(vec3(.30, .33, .35), vec3(.95, 1., 1.05), n.z * .5 + .5) * vSky;
  vec3 c = a.rgb * (1. - metal) * (sky + vec3(1.35, 1.3, 1.22) * nl * smoothstep(.15, .75, vSky));
  vec3 f0 = mix(vec3(.04), a.rgb, metal), f = f0 + (1. - f0) * pow(1. - nv, 5.) * (1. - rough);
  c += room(reflect(-v, n), rough) * f * mix(.25, 1., vSky);
  c += a.rgb * glow;
  float r = length(vLoc.xz);
  c += vec3(1.5, .34, .04) * uHeat * smoothstep(.34, .12, r) * (.35 + .65 * nv);
  o = vec4(tone(c), 1.) * uAlpha;
}`;
const GLASS = LIGHT + `
void main(){
  vec4 a = uMat[vMat * 2], b = uMat[vMat * 2 + 1];
  vec3 n = normalize(vNor), v = normalize(uEye - vPos);
  float back = dot(n, v) < 0. ? b.z : 1.;
  if (dot(n, v) < 0.) n = -n;
  float g = 1. - max(dot(n, v), 0.), k = mix(a.w, b.x, pow(g, b.y)) * back;
  vec3 c = a.rgb * mix(.75, 1.35, n.z * .5 + .5) + room(reflect(-v, n), .12) * (.04 + .4 * pow(g, 4.));
  o = vec4(tone(c), 1.) * k * uAlpha;
}`;
const FLAT = `#version 300 es
precision mediump float;
in vec3 vPos, vNor, vLoc; uniform vec4 uCol; out vec4 o;
void main(){ o = uCol; }`;
const SHADE_V = `#version 300 es
precision highp float;
uniform mat4 uView; uniform vec4 uBox; out vec2 vT;
void main(){ vT = vec2(gl_VertexID & 1, gl_VertexID >> 1); gl_Position = uView * vec4(mix(uBox.x, uBox.y, vT.x), mix(uBox.z, uBox.w, vT.y), 0., 1.); }`;
const SHADE_F = `#version 300 es
precision mediump float;
in vec2 vT; uniform sampler2D uTex; uniform float uAlpha; out vec4 o;
void main(){
  vec2 e = smoothstep(0., .12, vT) * smoothstep(0., .12, 1. - vT);
  float s = pow(texture(uTex, vT).r, .9) * .62 * e.x * e.y * uAlpha;
  o = vec4(vec3(.05, .10, .14) * s, s);
}`;

const rad = Math.PI / 180, FOV = 24 * rad, MID = [8.3, 0, 1.45];
export const HOME = {az: -58 * rad, el: 33 * rad, zoom: 1};
const mul = (a, b) => { // column-major a*b
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return o;
};
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], mix = (a, b, k) => a + (b - a) * k;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

export async function createRig(canvas, {onPick, onHover, onTurn, onDraw}) {
  const gl = canvas.getContext('webgl2', {antialias: true, alpha: true, premultipliedAlpha: true, stencil: true});
  if (!gl) return null;
  const raw = await (await fetch('truck.bin')).arrayBuffer(), hl = new DataView(raw).getUint32(0, true), body = 4 + hl;
  const M = JSON.parse(new TextDecoder().decode(new Uint8Array(raw, 4, hl)));

  const program = (v, f) => {
    const p = gl.createProgram();
    for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) {
      const h = gl.createShader(t);
      gl.shaderSource(h, s); gl.compileShader(h);
      if (!gl.getShaderParameter(h, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(h));
      gl.attachShader(p, h);
    }
    gl.linkProgram(p);
    const u = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const n = gl.getActiveUniform(p, i).name.replace('[0]', ''); u[n] = gl.getUniformLocation(p, n); }
    return {p, u};
  };
  const solid = program(VERT, SOLID), glass = program(VERT, GLASS), flat = program(VERT, FLAT), shade = program(SHADE_V, SHADE_F);
  const mats = new Float32Array(96 * 4);
  M.mats.forEach((m, i) => mats.set(m.slice(0, 8), i * 8));
  for (const q of [solid, glass]) { gl.useProgram(q.p); gl.uniform4fv(q.u.uMat, mats); }

  const mesh = (verts, idx) => {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.SHORT, false, 12, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 2, gl.UNSIGNED_BYTE, false, 12, 6);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 3, gl.BYTE, true, 12, 8);
    return {vao, n: idx.length};
  };
  const parts = {}, tex = {};
  for (const [k, p] of Object.entries(M.parts)) {
    if (k.endsWith('-shadow')) {
      const [w, h] = M.shadow;
      tex[k.split('-')[0]] = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex[k.split('-')[0]]);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, w, h, 0, gl.RED, gl.UNSIGNED_BYTE, new Uint8Array(raw, body + p.at, w * h));
      for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
    } else parts[k] = mesh(new Uint8Array(raw, body + p.at, p.v * 12), new Uint16Array(raw, body + p.at + p.v * 12, p.i));
  }
  { // unit cylinder around Y: the outline of a wheel
    const v = new Int16Array(200 * 6), ix = [], N = 48;
    for (let i = 0; i < N; i++) for (let e = 0; e < 2; e++) v.set([Math.cos(i / N * 2 * Math.PI) * 1800, e ? 1800 : -1800, Math.sin(i / N * 2 * Math.PI) * 1800], (i * 2 + e) * 6);
    for (let i = 0; i < N; i++) { const a = i * 2, b = (i + 1) % N * 2; ix.push(a, b, b + 1, a, b + 1, a + 1); if (i > 1) ix.push(0, a - 2, a, 1, a - 1, a + 1); }
    parts.hull = mesh(v, new Uint16Array(ix));
  }

  // Where each wheel is: centre of the pair, half width, radius
  const wheels = Array.from({length: 10}, (_, i) => {
    const t = M.stations.filter(s => s[0] === i && s[1].startsWith('tyre')), y = t.map(s => s[3]), half = {tyreS: .15, tyreD: .135, tyreT: .1925}[t[0][1]];
    const lo = Math.min(...y) - half, hi = Math.max(...y) + half;
    return {i, x: t[0][2], y: (lo + hi) / 2, z: t[0][4], half: (hi - lo) / 2, r: t[0][4], side: i & 1 ? 1 : -1, spin: i * .7};
  });

  const cam = {...HOME}, goal = {...HOME}, vel = {az: 0}, st = {sel: -1, hover: -1, alarm: -1, alarmCol: null, heat: [], shake: [], speed: 0, trailer: 1, lift: []};
  let W = 0, H = 0, view = null, eye = null, key = null, trailer = 1, dirty = true, dragging = false, last = performance.now(), centre = [.5, .5], place = null, fill = .9, pxm = 60, target = MID.slice(), visible = true;
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  function resize() {
    const r = canvas.getBoundingClientRect(), d = Math.min(2, devicePixelRatio || 1);
    if (!r.width) return;
    W = r.width; H = r.height;
    canvas.width = Math.round(W * d); canvas.height = Math.round(H * d);
    dirty = true;
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  function frameCamera(dt) {
    const k = calm.matches ? 1 : 1 - Math.exp(-dt * 7);
    if (!dragging && Math.abs(vel.az) > .01) { goal.az += vel.az * dt; vel.az *= Math.exp(-dt * 3.2); } else if (!dragging) vel.az = 0;
    let moving = false;
    for (const p of ['az', 'el', 'zoom']) {
      const d = goal[p] - cam[p];
      if (Math.abs(d) > 1e-4) { cam[p] += dragging && p !== 'zoom' ? d : d * k; moving = true; } else cam[p] = goal[p];
    }
    if (place) for (let i = 0; i < 2; i++) { const d = place[i] - centre[i]; if (Math.abs(d) > 2e-4) { centre[i] += d * k; moving = true; } }
    // Zooming in moves towards the chosen wheel
    const w = wheels[st.sel], z = w ? clamp((cam.zoom - 1) / .8, 0, 1) : 0, want = w ? [mix(MID[0], w.x, z), mix(0, w.y * .6, z), mix(MID[2], .7, z)] : MID;
    for (let i = 0; i < 3; i++) { const d = want[i] - target[i]; if (Math.abs(d) > .002) { target[i] += d * k; moving = true; } }
    const ce = Math.cos(cam.el), se = Math.sin(cam.el), ca = Math.cos(cam.az), sa = Math.sin(cam.az);
    pxm = Math.min(W * fill / 17.6, H / 8.2) * cam.zoom;
    const dist = H / (2 * Math.tan(FOV / 2) * pxm), dir = [ce * ca, ce * sa, se];
    eye = dir.map((v, i) => target[i] + v * dist);
    const r = [-sa, ca, 0], u = [-se * ca, -se * sa, ce];
    const V = new Float32Array([r[0], u[0], dir[0], 0, r[1], u[1], dir[1], 0, r[2], u[2], dir[2], 0, -dot(r, eye), -dot(u, eye), -dot(dir, eye), 1]);
    const f = 1 / Math.tan(FOV / 2), near = Math.max(1, dist - 14), far = dist + 24;
    const P = new Float32Array([f * H / W, 0, 0, 0, 0, f, 0, 0, 1 - 2 * centre[0], 2 * centre[1] - 1, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]);
    view = mul(P, V);
    // The lamp stays over the viewer's left shoulder, so no side of the truck is ever in the dark
    const la = cam.az - .75, ll = [Math.cos(la) * .55, Math.sin(la) * .55, .83], n = Math.hypot(...ll);
    key = ll.map(v => v / n);
    return moving;
  }

  function project(p) {
    const v = view, w = v[3] * p[0] + v[7] * p[1] + v[11] * p[2] + v[15];
    return [((v[0] * p[0] + v[4] * p[1] + v[8] * p[2] + v[12]) / w * .5 + .5) * W, (.5 - (v[1] * p[0] + v[5] * p[1] + v[9] * p[2] + v[13]) / w * .5) * H, w];
  }

  const bind = q => { gl.useProgram(q.p); gl.uniformMatrix4fv(q.u.uView, false, view); if (q.u.uEye) { gl.uniform3fv(q.u.uEye, eye); gl.uniform3fv(q.u.uKey, key); } };
  const draw = (m, count = m.n) => { gl.bindVertexArray(m.vao); gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, 0); };
  const shift = x => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]);
  const away = () => (1 - trailer) * 5; // an unhitched trailer rolls back and fades
  const gone = i => i >= 4 && trailer < .02;
  function wheelMatrix(w, y, s, turn) {
    const c = Math.cos(turn), n = Math.sin(turn), sh = st.shake[w.i] || 0, t = performance.now() / 1000;
    const dx = sh * Math.sin(t * 71 + w.i), dz = sh * Math.sin(t * 97 + w.i * 2) + (st.lift[w.i] ? .09 : 0);
    return new Float32Array([c * s, 0, -n, 0, 0, s, 0, 0, n * s, 0, c, 0, w.x + dx + (w.i >= 4 ? away() : 0), y, w.z + dz, 1]);
  }
  function drawWheel(q, w, alpha) {
    gl.uniform1f(q.u.uHeat, st.heat[w.i] || 0);
    gl.uniform1f(q.u.uAlpha, alpha);
    for (const s of M.stations) {
      if (s[0] !== w.i) continue;
      gl.uniformMatrix4fv(q.u.uModel, false, wheelMatrix(w, s[3], s[5], -w.spin * s[5]));
      draw(parts[s[1]]);
    }
    gl.uniform1f(q.u.uHeat, 0);
  }
  function hull(w, px, col) {
    const g = px / pxm, r = w.r + g, h = w.half + g;
    gl.uniform4fv(flat.u.uCol, col);
    gl.uniformMatrix4fv(flat.u.uModel, false, new Float32Array([r, 0, 0, 0, 0, h, 0, 0, 0, 0, r, 0, w.x + (w.i >= 4 ? away() : 0), w.y, w.z + (st.lift[w.i] ? .09 : 0), 1]));
    draw(parts.hull);
  }
  function outline(w, rings) { // rings around the wheel, visible through everything in front of it
    gl.enable(gl.STENCIL_TEST); gl.disable(gl.DEPTH_TEST);
    gl.clear(gl.STENCIL_BUFFER_BIT);
    gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
    gl.stencilFunc(gl.ALWAYS, 1, 255);
    gl.colorMask(false, false, false, false); hull(w, 1, [0, 0, 0, 0]); gl.colorMask(true, true, true, true);
    gl.stencilFunc(gl.NOTEQUAL, 1, 255);
    for (const [px, col] of rings) hull(w, px, col);
    gl.disable(gl.STENCIL_TEST); gl.enable(gl.DEPTH_TEST);
  }

  function render() {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const tr = trailer * trailer * (3 - 2 * trailer);

    gl.useProgram(shade.p); gl.uniformMatrix4fv(shade.u.uView, false, view); gl.depthMask(false); gl.bindVertexArray(null);
    const [, , x0, x1, y0, y1] = M.shadow;
    for (const [k, a, dx] of [['tractor', 1, 0], ['trailer', tr, away()]]) {
      if (a < .01) continue;
      gl.uniform4f(shade.u.uBox, x0 + dx, x1 + dx, y0, y1); gl.uniform1f(shade.u.uAlpha, a);
      gl.bindTexture(gl.TEXTURE_2D, tex[k]); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    gl.depthMask(true);

    bind(solid);
    gl.uniform1f(solid.u.uHeat, 0); gl.uniform1f(solid.u.uAlpha, 1);
    gl.uniformMatrix4fv(solid.u.uModel, false, shift(0)); draw(parts['tractor-solid']);
    if (tr > .01) { gl.uniform1f(solid.u.uAlpha, tr); gl.uniformMatrix4fv(solid.u.uModel, false, shift(away())); draw(parts['trailer-solid']); }
    for (const w of wheels) if (!gone(w.i)) drawWheel(solid, w, w.i >= 4 ? tr : 1);

    bind(glass); gl.depthMask(false);
    gl.uniform1f(glass.u.uAlpha, tr); gl.uniformMatrix4fv(glass.u.uModel, false, shift(away()));
    if (tr > .01) draw(parts['trailer-glass']);
    gl.uniform1f(glass.u.uAlpha, 1); gl.uniformMatrix4fv(glass.u.uModel, false, shift(0)); draw(parts['tractor-glass']);

    const sel = wheels[st.sel], hov = wheels[st.hover], al = wheels[st.alarm];
    if (sel && !gone(st.sel)) { // the chosen wheel shows through whatever covers it
      bind(solid); gl.depthFunc(gl.GREATER); drawWheel(solid, sel, .55); gl.depthFunc(gl.LESS);
    }
    bind(flat);
    if (hov && hov !== sel && !gone(st.hover)) outline(hov, [[3.5, [1, 1, 1, 1]]]);
    if (al && al !== sel && !gone(st.alarm)) outline(al, [[5, st.alarmCol]]);
    if (sel && !gone(st.sel)) outline(sel, [[4, [1, 1, 1, 1]], [7.5, al === sel ? st.alarmCol : [.07, .07, .07, 1]]]);
    gl.depthMask(true);
  }

  function step(now) {
    const dt = Math.min(.05, (now - last) / 1000);
    last = now;
    if (!visible || !W || document.hidden) return;
    const moving = frameCamera(dt), rolling = st.speed > .1 && !calm.matches;
    const d = st.trailer - trailer;
    if (d) { trailer = calm.matches || Math.abs(d) < .01 ? st.trailer : trailer + Math.sign(d) * Math.min(Math.abs(d), dt * 1.4); dirty = true; }
    if (rolling) for (const w of wheels) if (!st.lift[w.i]) w.spin = (w.spin + Math.min(9, st.speed / .52) * dt) % (2 * Math.PI); // faster than this the eye sees it standing still
    if (moving || rolling || dirty) { render(); dirty = false; }
    onDraw?.(now, moving);
  }
  requestAnimationFrame(function loop(now) { requestAnimationFrame(loop); step(now); });

  function pick(x, y) {
    // A ray through the pixel against each wheel as a cylinder
    const f = 2 * Math.tan(FOV / 2) / H, px = (x - centre[0] * W) * f, py = (centre[1] * H - y) * f;
    const ca = Math.cos(cam.az), sa = Math.sin(cam.az), ce = Math.cos(cam.el), se = Math.sin(cam.el);
    const d = [-sa * px - se * ca * py - ce * ca, ca * px - se * sa * py - ce * sa, ce * py - se];
    let best = -1, bt = 1e9;
    for (const w of wheels) {
      if (gone(w.i)) continue;
      const ox = eye[0] - w.x - (w.i >= 4 ? away() : 0), oz = eye[2] - w.z, R = w.r * 1.12, h = w.half * 1.25;
      const a = d[0] * d[0] + d[2] * d[2], b = ox * d[0] + oz * d[2], c = ox * ox + oz * oz - R * R, q = b * b - a * c;
      const hits = [-1, 1].map(s => (w.y + s * h - eye[1]) / d[1]).filter(t => (ox + d[0] * t) ** 2 + (oz + d[2] * t) ** 2 < R * R);
      if (q > 0) { const t = (-b - Math.sqrt(q)) / a; if (Math.abs(eye[1] + d[1] * t - w.y) < h) hits.push(t); }
      for (const t of hits) if (t > 0 && t < bt) { bt = t; best = w.i; }
    }
    return best;
  }

  // The wheel labels lie above the canvas, so the box around both listens: the truck turns and zooms under them too
  const box = canvas.parentElement;
  const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const fingers = new Map();
  let start = null, moved = false, pinch = 0;
  box.addEventListener('pointerdown', e => {
    if (e.button || e.ctrlKey) return; // Ctrl+click is the right click of a Mac: the menu opens and no release follows
    fingers.set(e.pointerId, at(e));
    e.target.setPointerCapture(e.pointerId);
    if (fingers.size === 1) { start = [...at(e), e.timeStamp]; moved = false; vel.az = 0; } else pinch = spread();
  });
  const spread = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };
  box.addEventListener('pointermove', e => {
    const p = at(e), was = fingers.get(e.pointerId);
    if (!was) { if (e.target !== canvas) return; const h = pick(...p); if (h !== st.hover) { st.hover = h; dirty = true; canvas.style.cursor = h >= 0 ? 'pointer' : 'grab'; onHover?.(h); } return; }
    fingers.set(e.pointerId, p);
    if (fingers.size === 2) { const s = spread(); zoom(s / (pinch || s)); pinch = s; moved = true; return; }
    if (!moved && Math.hypot(p[0] - start[0], p[1] - start[1]) < 5) return;
    if (!moved) { moved = dragging = true; canvas.setPointerCapture(e.pointerId); canvas.style.cursor = 'grabbing'; onTurn?.(); } // captured here, a turn never ends as a click on a label
    const da = -(p[0] - was[0]) * .0065, dt = Math.max(1, e.timeStamp - start[2]) / 1000;
    start[2] = e.timeStamp;
    goal.az += da;
    vel.az = mix(vel.az, clamp(da / dt, -5, 5), .35);
    if (e.pointerType !== 'touch') goal.el = clamp(goal.el + (p[1] - was[1]) * .005, 6 * rad, 78 * rad);
  });
  const up = e => {
    if (!fingers.delete(e.pointerId)) return;
    if (e.type === 'pointerup' && !moved && e.target === canvas) { const w = pick(...at(e)); if (w >= 0) onPick(w); }
    if (e.timeStamp - (start?.[2] ?? 0) > 80) vel.az = 0; // the hand stopped before it let go
    if (!fingers.size) { dragging = false; canvas.style.cursor = 'grab'; }
  };
  box.addEventListener('pointerup', up);
  box.addEventListener('pointercancel', up);
  canvas.addEventListener('pointerleave', () => { if (st.hover >= 0) { st.hover = -1; dirty = true; } });
  const zoom = k => { goal.zoom = clamp(goal.zoom * k, .8, 3.4); };
  box.addEventListener('wheel', e => { if (innerWidth <= 980 && !e.ctrlKey) return; e.preventDefault(); zoom(Math.exp(-clamp(e.deltaY, -60, 60) * .004)); onTurn?.(); }, {passive: false});
  canvas.addEventListener('dblclick', e => { if (pick(...at(e)) < 0) home(); });
  canvas.addEventListener('keydown', e => {
    const k = {ArrowLeft: ['az', -.2], ArrowRight: ['az', .2], ArrowUp: ['el', .1], ArrowDown: ['el', -.1]}[e.key];
    if (k) { goal[k[0]] += k[1]; goal.el = clamp(goal.el, 6 * rad, 78 * rad); }
    else if (e.key === '+' || e.key === '=') zoom(1.2);
    else if (e.key === '-') zoom(1 / 1.2);
    else if (e.key === 'Home') home();
    else return;
    e.preventDefault(); onTurn?.();
  });
  canvas.addEventListener('webglcontextlost', () => location.reload());
  const near = (a, to) => to + Math.round((a - to) / (2 * Math.PI)) * 2 * Math.PI; // the same direction, the short way round
  function home() { vel.az = 0; Object.assign(goal, {el: HOME.el, zoom: 1, az: near(goal.az, HOME.az)}); }

  return {
    wheels, project,
    pxPerM: () => pxm,
    set(v) { // a half-hidden window gets no animation frames; the data still moves the picture then
      Object.assign(st, v); dirty = true;
      if (performance.now() - last > 250) step(performance.now());
    },
    frame(c, k) { if (!place || k !== fill) centre = [...c]; place = c; fill = k; dirty = true; }, // slides there, except on a new layout
    show(v) { visible = v; dirty = true; },
    home,
    look(i, atOnce) { // turn so that the wheel is on the near side; leave the view alone if it already is
      const w = wheels[i], s = Math.sin(goal.az) * w.side;
      if (s < .35) { vel.az = 0; goal.az = near(goal.az, w.side < 0 ? HOME.az : HOME.az + Math.PI); }
      if (atOnce) Object.assign(cam, goal);
    },
    away, gone,
  };
}
