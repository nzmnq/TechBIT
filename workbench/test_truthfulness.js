'use strict';

const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { fork, spawn } = require('child_process');
const { TechBitV2Engine } = require('./v2_engine');
const { createServer, generateV2SimPackets, getListenHost } = require('./server');

let passed = 0;

function test(name, fn) {
  return Promise.resolve()
    .then(fn)
    .then(() => {
      passed += 1;
      console.log(`  [PASS] ${name}`);
    })
    .catch((err) => {
      console.error(`  [FAIL] ${name}`);
      console.error(err);
      process.exitCode = 1;
    });
}

function makeAxlePacket(slot, overrides = {}) {
  return {
    type: 'techbit_c3_node',
    nodeId: `C3_SLOT${slot}`,
    slot,
    fromTrailer: slot >= 3,
    left: {
      rmsMv: 25.0,
      rmsMmS: 1.15,
      peakMmS: 3.0,
      crest: 2.6,
      kurtosis: 3.05,
      hfEnergy: 0.24,
      dcOffsetMv: 1650,
      fDomHz: 240,
      clip: false,
      tempC: 34.0,
      rh: 44.0,
      shtOk: true,
      spectrum: new Array(32).fill(10),
      ...(overrides.left || {}),
    },
    right: {
      rmsMv: 25.5,
      rmsMmS: 1.18,
      peakMmS: 3.1,
      crest: 2.6,
      kurtosis: 3.08,
      hfEnergy: 0.25,
      dcOffsetMv: 1648,
      fDomHz: 245,
      clip: false,
      tempC: 34.2,
      rh: 44.5,
      shtOk: true,
      spectrum: new Array(32).fill(10),
      ...(overrides.right || {}),
    },
    i2c: { sda: 8, scl: 9, addr: '0x44', err: 0 },
    can: { ready: true, tx: 10, err: 0 },
  };
}

async function startServer(options = {}) {
  const ctx = createServer({ disableTimers: true, persistDatasets: false, ...options });
  await new Promise((resolve) => ctx.server.listen(0, '127.0.0.1', resolve));
  ctx.port = ctx.server.address().port;
  ctx.close = () => {
    ctx.server.closeAllConnections();
    return new Promise((resolve) => ctx.server.close(resolve));
  };
  return ctx;
}

// Plain http.request: unlike fetch it lets a test choose Host, Origin and a malformed path.
// With `firstChunk` it resolves on the first data of a stream that never ends (SSE).
function request(port, { method = 'GET', path: reqPath = '/', headers = {}, body, firstChunk = false } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, method, path: reqPath, headers, agent: false }, (res) => {
      let text = '';
      const done = () => {
        let json = null;
        try {
          json = JSON.parse(text);
        } catch (_) {}
        resolve({ status: res.statusCode, headers: res.headers, text, json });
      };
      res.setEncoding('utf-8');
      res.on('data', (chunk) => {
        text += chunk;
        if (firstChunk) {
          done();
          req.destroy();
        }
      });
      res.on('end', done);
      res.on('error', reject);
    });
    req.on('error', reject);
    req.end(body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body));
  });
}

function post(port, reqPath, body = {}, headers = {}) {
  return request(port, { method: 'POST', path: reqPath, body, headers });
}

async function waitFor(check, what, timeoutMs = 5000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const value = await check();
    if (value) return value;
    if (Date.now() > deadline) throw new Error(`Timed out: ${what}`);
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
}

function makeTempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'workbench-test-'));
}

async function runAll() {
  console.log('\nTechBIT v2.3 ML & React Router SPA — Truthfulness, Auto-Baseline & Dataset Test Suite\n');

  await test('1. Cold boot defaults to Hyundai Santa Fe (crossover) + mvp_front strictly OFFLINE', () => {
    const eng = new TechBitV2Engine();
    eng.update(1000);
    const snap = eng.getSnapshot(1000);
    assert.strictEqual(snap.config.rigProfile, 'mvp_front');
    assert.strictEqual(snap.config.vehicleClass, 'crossover');
    assert.strictEqual(snap.indicator.expectedWheels, 2);
    assert.strictEqual(snap.indicator.driverSeverity, 'STANDBY');
  });

  await test('2. Independent per-module sensor config for T1-L, T1-R, and S3 Master', () => {
    const eng = new TechBitV2Engine({ rigProfile: 'mvp_front' });
    eng.updateConfig({
      moduleSensors: {
        frontLeft: { vib: 'piezo_mcp6002', temp: 'sht40' },
        frontRight: { vib: 'mems_imu', temp: 'ntc' },
        s3Master: { mode: 's3_usb_bench', link: 'usb_direct' },
      },
    });
    eng.ingestPacket(
      makeAxlePacket(1, {
        left: { dcOffsetMv: 760, rh: 91.0, shtOk: true },
        right: { dcOffsetMv: 760, rh: 91.0, shtOk: true },
      }),
      1000
    );
    eng.update(1100);
    assert.strictEqual(eng.axles[0].left.vrefStatus, 'FAULT');
    assert.strictEqual(eng.axles[0].left.humidityWarn, true);
    assert.strictEqual(eng.axles[0].right.vrefStatus, 'NA');
    assert.strictEqual(eng.axles[0].right.humidityWarn, false);
  });

  await test('3. Hyundai Santa Fe Auto-Baseline + Kurtosis/HF catches low-RMS bearing fault (1.15 mm/s)', () => {
    const eng = new TechBitV2Engine({
      rigProfile: 'mvp_front',
      vehicleClass: 'crossover',
      baselineMinSamples: 20,
      yellowConfirmSec: 8,
      redConfirmSec: 5,
    });
    let t = 1000;

    // 25 calm Santa Fe frames (~0.45 mm/s) -> learns own quiet baseline
    for (let i = 0; i < 25; i++) {
      t += 1000;
      const j = i % 2 === 0 ? 0.03 : -0.03;
      eng.ingestPacket(
        makeAxlePacket(1, {
          left: { rmsMmS: 0.45 + j, kurtosis: 3.0, hfEnergy: 0.24, tempC: 31.0 },
          right: { rmsMmS: 0.46 - j, kurtosis: 3.1, hfEnergy: 0.25, tempC: 31.2 },
        }),
        t
      );
      eng.update(t);
    }
    assert.strictEqual(eng.axles[0].left.baseline.ready, true);
    assert.strictEqual(eng.axles[0].right.baseline.ready, true);
    assert.strictEqual(eng.indicator.driverSeverity, 'GREEN');

    // Early worn bearing on T1-R: only 1.15 mm/s (3x below truck 3.5 mm/s!), but kurtosis=6.4, HF=0.64 -> YELLOW!
    for (let i = 0; i < 10; i++) {
      t += 1000;
      eng.ingestPacket(
        makeAxlePacket(1, {
          left: { rmsMmS: 0.46, kurtosis: 3.0, hfEnergy: 0.24, tempC: 31.5 },
          right: { rmsMmS: 1.15, kurtosis: 6.4, hfEnergy: 0.64, tempC: 35.5 },
        }),
        t
      );
      eng.update(t);
    }
    assert.strictEqual(eng.indicator.driverSeverity, 'YELLOW');
    assert.strictEqual(eng.indicator.wheelCode, 'T1-R');
    assert.strictEqual(eng.axles[0].lastReason, 'ML_BEARING_IMPULSE');
  });

  await test('4. MVP 2-wheel cobblestone stays GREEN with roughRoadActive=true', () => {
    const eng = new TechBitV2Engine({ rigProfile: 'mvp_front', vehicleClass: 'crossover', yellowConfirmSec: 5 });
    let t = 1000;
    for (let step = 0; step < 25; step++) {
      t += 400;
      const pkts = generateV2SimPackets('cobblestone', step * 400, step + 1, 'mvp_front', eng.config);
      for (const p of pkts) eng.ingestPacket(p, t);
      eng.update(t);
    }
    assert.strictEqual(eng.indicator.roughRoadActive, true);
    assert.strictEqual(eng.indicator.driverSeverity, 'GREEN');
    assert.strictEqual(eng.burstEvents.length, 0);
  });

  await test('5. Single-wheel pothole clip triggers POTHOLE_GUARD without false alarm', () => {
    const eng = new TechBitV2Engine({ rigProfile: 'mvp_front', vehicleClass: 'crossover' });
    eng.ingestPacket(makeAxlePacket(1, { left: { rmsMmS: 0.48 }, right: { rmsMmS: 0.48 } }), 1000);
    eng.update(1100);
    eng.ingestPacket(
      makeAxlePacket(1, { left: { rmsMmS: 3.2, peakMmS: 19.0, crest: 6.2, kurtosis: 8.2, hfEnergy: 0.25, clip: true } }),
      1300
    );
    eng.update(1400);
    assert.strictEqual(eng.indicator.driverSeverity, 'GREEN');
    assert.ok(eng.indicator.potholeCount >= 1);
    assert.strictEqual(eng.axles[0].lastReason, 'POTHOLE_GUARD');
  });

  await test('6. Full 10-wheel truck profile: sustained ΔT > 18°C -> YELLOW after 60s, then RED + buzzer', () => {
    const eng = new TechBitV2Engine({ rigProfile: 'full_10', vehicleClass: 'truck', yellowConfirmSec: 60, redConfirmSec: 5 });
    let t = 1000;
    for (let s = 1; s <= 5; s++) eng.ingestPacket(makeAxlePacket(s), t);
    eng.update(t);

    for (let sec = 0; sec < 60; sec++) {
      t += 1000;
      for (let s = 1; s <= 5; s++) {
        eng.ingestPacket(
          s === 4 ? makeAxlePacket(4, { left: { tempC: 58.0 }, right: { tempC: 34.0 } }) : makeAxlePacket(s),
          t
        );
      }
      eng.update(t);
    }
    assert.strictEqual(eng.indicator.driverSeverity, 'YELLOW');
    assert.strictEqual(eng.indicator.wheelCode, 'P2-L');

    for (let sec = 0; sec < 6; sec++) {
      t += 1000;
      eng.ingestPacket(makeAxlePacket(4, { left: { tempC: 103.0 }, right: { tempC: 34.0 } }), t);
      eng.update(t);
    }
    assert.strictEqual(eng.indicator.driverSeverity, 'RED');
    assert.strictEqual(eng.indicator.buzzerOn, true);
  });

  await test('7. Shadow Mode records ANOMALY_BURST silently while keeping driver LED GREEN', () => {
    const eng = new TechBitV2Engine({ rigProfile: 'mvp_front', shadowModeEnabled: true });
    eng.ingestPacket(
      makeAxlePacket(1, { left: { tempC: 34.0, rmsMmS: 0.5 }, right: { tempC: 46.5, rmsMmS: 0.9 } }),
      2000
    );
    eng.update(2100);
    assert.strictEqual(eng.indicator.driverSeverity, 'GREEN');
    assert.strictEqual(eng.indicator.shadowCount, 1);
    assert.strictEqual(eng.burstEvents[0].severity, 'SHADOW');
  });

  await test('8. HTTP Server SPA routes (/, /blackbox, /dataset, /cli) + Dataset Recorder CSV/JSON export', async () => {
    const { server } = createServer({ disableTimers: true, persistDatasets: false });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${server.address().port}`;

    try {
      for (const route of ['/', '/blackbox', '/dataset', '/cli']) {
        const res = await fetch(`${base}${route}`);
        assert.strictEqual(res.status, 200, `Expected 200 for SPA route ${route}`);
        const html = await res.text();
        assert.ok(html.includes('<div id="root"></div>'));
      }

      // Start STO / Santa Fe recording session
      let res = await fetch(`${base}/api/dataset/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vehicle_model: 'Hyundai Santa Fe',
          condition: 'BEFORE_REPAIR',
          fault_label: 'BEARING_WEAR_EARLY',
          fault_wheel: 'AXLE1_RIGHT',
        }),
      });
      const started = await res.json();
      assert.strictEqual(started.ok, true);
      const sessionId = started.passport.session_id;

      // Mark speed 60 km/h + send live telemetry + mark pothole + send another frame
      await fetch(`${base}/api/dataset/mark`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ speedKmh: 60 }),
      });
      await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...makeAxlePacket(1, { right: { rmsMmS: 1.4, kurtosis: 6.8, hfEnergy: 0.65 } }), _source: 'serial' }),
      });
      await fetch(`${base}/api/dataset/mark`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eventTag: 'POTHOLE' }),
      });
      await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...makeAxlePacket(1), _source: 'serial' }),
      });
      await fetch(`${base}/api/dataset/mark`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roughRoadMode: true }),
      });
      await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...makeAxlePacket(1), _source: 'serial' }),
      });
      await fetch(`${base}/api/dataset/mark`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roughRoadMode: false }),
      });

      res = await fetch(`${base}/api/dataset/stop`, { method: 'POST' });
      const stopped = await res.json();
      assert.strictEqual(stopped.ok, true);
      assert.strictEqual(stopped.sampleCount, 3);
      assert.strictEqual(stopped.dataset.sessions[0].rough_road_frames, 1);

      const csv = await (await fetch(`${base}/api/dataset/export/${sessionId}?format=csv`)).text();
      assert.ok(csv.includes('kurtosis_L,kurtosis_R,hf_energy_L,hf_energy_R'));
      assert.ok(csv.includes('BEARING_WEAR_EARLY'));
      assert.ok(csv.includes('POTHOLE'));
      assert.ok(csv.includes('ROUGH_ROAD'));

      const jsonObj = await (await fetch(`${base}/api/dataset/export/${sessionId}?format=json`)).json();
      assert.strictEqual(jsonObj.passport.vehicle_model, 'Hyundai Santa Fe');
      assert.strictEqual(jsonObj.samples.length, 3);
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });

  await test('9. Switchable Log Modes (features, features_fft, raw_adc) + C3 rawB64 decode & RAW 9kHz export', async () => {
    const { server } = createServer({ disableTimers: true, persistDatasets: false });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${server.address().port}`;

    try {
      // Build a real 12-bit 256-sample Base64 raw frame identical to ESP32-C3 `log raw`
      const rawBuf = Buffer.alloc(256 * 2);
      for (let i = 0; i < 256; i++) rawBuf.writeUInt16LE(2048 + Math.round(Math.sin(i * 0.4) * 320), i * 2);
      const rawB64 = rawBuf.toString('base64');

      // 1) Compact features-only session (Cloud / LTE format)
      await fetch(`${base}/api/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'config', config: { logMode: 'features' } }),
      });
      let res = await fetch(`${base}/api/dataset/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vehicle_model: 'Skoda Octavia', condition: 'AFTER_REPAIR', log_mode: 'features' }),
      });
      const sCompact = (await res.json()).passport.session_id;
      await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...makeAxlePacket(1), _source: 'serial' }),
      });
      await fetch(`${base}/api/dataset/stop`, { method: 'POST' });

      const compactCsv = await (await fetch(`${base}/api/dataset/export/${sCompact}?format=csv`)).text();
      assert.ok(!compactCsv.includes('spec_L_0'), 'Compact features CSV should omit FFT columns');

      // 2) Switch to RAW 9 kHz mode mid-workflow and verify ESP command queued + rawB64 decoded + RAW CSV exported
      res = await fetch(`${base}/api/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'config', config: { logMode: 'raw_adc' } }),
      });
      assert.strictEqual((await res.json()).state.config.logMode, 'raw_adc');

      res = await fetch(`${base}/api/dataset/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vehicle_model: 'Hyundai Santa Fe',
          condition: 'BEFORE_REPAIR',
          fault_label: 'BEARING_WEAR_EARLY',
          log_mode: 'raw_adc',
        }),
      });
      const sRaw = (await res.json()).passport.session_id;

      const pktRaw = makeAxlePacket(1, {
        left: { rawB64, spectrum: new Array(32).fill(12.5) },
        right: { rawB64, spectrum: new Array(32).fill(48.2), kurtosis: 6.9, hfEnergy: 0.67 },
      });
      pktRaw.sampleRateHz = 9000;
      const telAck = await (await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...pktRaw, _source: 'serial' }),
      })).json();
      assert.ok(telAck.commands.includes('log raw'), 'Expected ESP32 command `log raw` queued');

      const stopRaw = await (await fetch(`${base}/api/dataset/stop`, { method: 'POST' })).json();
      assert.strictEqual(stopRaw.ok, true);
      assert.strictEqual(stopRaw.dataset.sessions[0].has_raw, true);
      assert.strictEqual(stopRaw.dataset.sessions[0].raw_frames, 1);

      const fftCsv = await (await fetch(`${base}/api/dataset/export/${sRaw}?format=csv`)).text();
      assert.ok(fftCsv.includes('spec_L_0') && fftCsv.includes('spec_R_31'), 'FFT+RAW CSV must include 32-band spectra');

      const rawCsv = await (await fetch(`${base}/api/dataset/export/${sRaw}?format=raw`)).text();
      const rawLines = rawCsv.trim().split('\n');
      assert.strictEqual(rawLines.length, 257, 'Expected 1 header + 256 raw 9 kHz ADC rows');
      assert.ok(rawLines[0].includes('sample_rate_hz,adc_L,mv_L,adc_R,mv_R'));

      // Verify SSE state does NOT bloat payload with 256-sample arrays
      const stateJson = await (await fetch(`${base}/api/state`)).json();
      assert.strictEqual(stateJson.axles[0].left.rawAdc, undefined);
      assert.strictEqual(stateJson.axles[0].left.hasRawAdc, true);
      assert.strictEqual(stateJson.axles[0].left.rawSamplesCount, 256);
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });

  await test('10. Admin SPA routes (/incidents, /test, /settings), live passport edit, undo-mark, session PATCH/DELETE & techbit_axle', async () => {
    const { server } = createServer({ disableTimers: true, persistDatasets: false });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${server.address().port}`;

    try {
      for (const route of ['/incidents', '/test', '/settings']) {
        const res = await fetch(`${base}${route}`);
        assert.strictEqual(res.status, 200, `Expected 200 for route ${route}`);
      }

      // Start recording, update passport live, mark & undo pothole, ingest techbit_axle
      let res = await fetch(`${base}/api/dataset/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vehicle_model: 'Hyundai Santa Fe', condition: 'BEFORE_REPAIR' }),
      });
      const started = await res.json();
      const sid = started.passport.session_id;

      await fetch(`${base}/api/dataset/passport`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fault_label: 'BRAKE_CALIPER_STUCK', mechanic_notes: 'Live edit test' }),
      });

      await fetch(`${base}/api/dataset/mark`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eventTag: 'POTHOLE' }),
      });
      await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: 'techbit_axle',
          nodeId: 'C3_4A1F2C',
          slot: 1,
          tL: 38.4,
          tR: 39.1,
          vL: 0.84,
          vR: 0.91,
          fL: 142,
          fR: 138,
          kL: 3.1,
          kR: 3.0,
          rx: 50,
          lost: 2,
          _source: 'serial',
        }),
      });
      await fetch(`${base}/api/dataset/undo-mark`, { method: 'POST' });

      const stopped = await (await fetch(`${base}/api/dataset/stop`, { method: 'POST' })).json();
      assert.strictEqual(stopped.ok, true);
      assert.strictEqual(stopped.dataset.sessions[0].fault_label, 'BRAKE_CALIPER_STUCK');
      assert.strictEqual(stopped.dataset.sessions[0].pothole_marks, 0);

      // Edit saved session metadata via PATCH
      const patched = await (await fetch(`${base}/api/dataset/session/${sid}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ condition: 'AFTER_REPAIR', fault_label: 'HEALTHY_BASELINE' }),
      })).json();
      assert.strictEqual(patched.ok, true);
      assert.strictEqual(patched.dataset.sessions[0].condition, 'AFTER_REPAIR');

      // Delete saved session
      const deleted = await (await fetch(`${base}/api/dataset/session/${sid}`, {
        method: 'DELETE',
      })).json();
      assert.strictEqual(deleted.ok, true);
      assert.strictEqual(deleted.dataset.sessions.length, 0);

      // Verify techbit_axle lostCount landed in state
      const st = await (await fetch(`${base}/api/state`)).json();
      assert.strictEqual(st.axles[0].lostCount, 2);
      assert.strictEqual(st.axles[0].rxCount, 50);
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });

  await test('11. COM-port auto-detection of vehicleClass & axle topology from techbit_s3_master', () => {
    const eng = new TechBitV2Engine();
    // 1) Truck with 5 nodes including trailer -> auto switches to truck + full_10
    eng.ingestPacket(
      {
        type: 'techbit_s3_master',
        deviceId: 'S3_TRUCK',
        vehicleClass: 'truck',
        tractorId: 'TR_777',
        trailerId: 'TL_014',
        sdMounted: true,
        sdEvents: 42,
        canRx: 900,
        nodes: [
          { id: 'C3_1', slot: 1, online: true, trailer: false, tL: 38, tR: 39, vL: 1.0, vR: 1.1 },
          { id: 'C3_4', slot: 4, online: true, trailer: true, tL: 43, tR: 44, vL: 1.1, vR: 1.2 },
        ],
      },
      1000
    );
    eng.update(1100);
    assert.strictEqual(eng.config.vehicleClass, 'truck');
    assert.strictEqual(eng.config.rigProfile, 'full_10');
    assert.strictEqual(eng.s3Master.sdMounted, true);
    assert.strictEqual(eng.s3Master.sdEvents, 42);

    // 2) Manual user override to tractor_4 is NOT overwritten while S3 topology stays unchanged
    eng.updateConfig({ rigProfile: 'tractor_4' });
    eng.ingestPacket(
      {
        type: 'techbit_s3_master',
        deviceId: 'S3_TRUCK',
        vehicleClass: 'truck',
        tractorId: 'TR_777',
        trailerId: 'TL_014',
        nodes: [
          { id: 'C3_1', slot: 1, online: true, trailer: false, tL: 38, tR: 39, vL: 1.0, vR: 1.1 },
          { id: 'C3_4', slot: 4, online: true, trailer: true, tL: 43, tR: 44, vL: 1.1, vR: 1.2 },
        ],
      },
      1500
    );
    assert.strictEqual(eng.config.rigProfile, 'tractor_4');

    // 3) Switching to an MVP crossover S3 -> auto switches to crossover + mvp_front
    eng.ingestPacket(
      {
        type: 'techbit_s3_master',
        deviceId: 'S3_MVP',
        vehicleClass: 'crossover',
        tractorId: 'SANTA_FE_MVP',
        trailerId: '',
        nodes: [{ id: 'C3_1', slot: 1, online: true, trailer: false, tL: 32, tR: 32, vL: 0.45, vR: 0.46 }],
      },
      2000
    );
    assert.strictEqual(eng.config.vehicleClass, 'crossover');
    assert.strictEqual(eng.config.rigProfile, 'mvp_front');
  });

  await test('12. Stage 2 health telemetry, Stage 3 logger source, paired single-sensor techbit_axle & techbit_main_v2', async () => {
    const { server } = createServer({ disableTimers: true, persistDatasets: false });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${server.address().port}`;

    try {
      // 1) Paired single-sensor techbit_axle (C3_9FA080 on T1-L online, C3_9F6FE8 on T1-R offline)
      //    with full DSP peak/crest/tonality/bandLow + distinct per-node rx/lost counters
      let res = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: 'techbit_axle',
          id: 'C3_9FA080',
          slot: 1,
          side: 'L',
          online: true,
          tL: 34.5,
          tR: 34.5,
          vL: 0.72,
          vR: 0.72,
          pkL: 3.6,
          crL: 5.0,
          tonL: 2.4,
          lowL: 0.38,
          fL: 190,
          kL: 3.1,
          hfL: 0.61,
          rx: 320,
          lost: 1,
          _source: 'logger',
        }),
      });
      assert.strictEqual(res.status, 200);

      res = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: 'techbit_axle',
          id: 'C3_9F6FE8',
          slot: 1,
          side: 'R',
          online: false,
          tL: 35.0,
          vL: 0.99,
          rx: 10,
          lost: 4,
          _source: 'logger',
        }),
      });
      assert.strictEqual(res.status, 200);

      // 2) Subsequent techbit_s3_master WITH populated nodes[] (mirroring L onto R like real s3_master)
      //    MUST NOT resurrect offline T1-R or overwrite real peak/crest from techbit_axle!
      res = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: 'techbit_s3_master',
          n: 1,
          boot: 22,
          deviceId: 'S3_5BCA80',
          fw: '2.4.0-mvp',
          vehicleClass: 'crossover',
          tractorId: 'SANTA_FE_MVP',
          sdMounted: true,
          sdEvents: 4,
          canRx: 640,
          nodes: [
            { id: 'C3_9FA080', slot: 1, online: true, trailer: false, tL: 34.5, tR: 34.5, vL: 0.72, vR: 0.72 },
            { id: 'C3_9F6FE8', slot: 1, online: false, trailer: false, tL: 35.0, tR: 35.0, vL: 0.99, vR: 0.99 },
          ],
          health: {
            can: { rx: 640, dropped: 1, busOff: 0, rxMissed: 2, rxOverrun: 0 },
            maxLoopMs: 14,
            freeHeap: 215040,
            sd: 'OK',
            nodes: { C3_9FA080: { rx: 320, lost: 1, resync: 1, offlineSec: 3 } },
          },
          _source: 'logger',
        }),
      });
      assert.strictEqual(res.status, 200);

      // 3) techbit_time accepted cleanly (HTTP 200)
      res = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'techbit_time', utc: 1796565600, iso: '2026-12-06T12:00:00Z', _source: 'logger' }),
      });
      assert.strictEqual(res.status, 200);

      let st = await (await fetch(`${base}/api/state`)).json();
      assert.strictEqual(st.source.mode, 'logger');
      assert.strictEqual(st.s3Master.timeSet, true);
      assert.strictEqual(st.s3Master.health.can.dropped, 1);
      assert.strictEqual(st.s3Master.health.can.rxMissed, 2);
      assert.strictEqual(st.s3Master.health.maxLoopMs, 14);
      assert.strictEqual(st.s3Master.health.freeHeap, 215040);
      assert.strictEqual(st.s3Master.health.sd, 'OK');
      assert.strictEqual(st.s3Master.health.nodes.C3_9FA080.offlineSec, 3);
      // Paired single-sensor integrity: T1-L online with real crest/peak, T1-R stays offline, counters aggregated (not clobbered!)
      assert.strictEqual(st.axles[0].left.online, true);
      assert.strictEqual(st.axles[0].right.online, false);
      assert.strictEqual(st.axles[0].left.peakMmS, 3.6);
      assert.strictEqual(st.axles[0].left.crest, 5.0);
      assert.strictEqual(st.axles[0].left.tonality, 2.4);
      assert.strictEqual(st.axles[0].left.bandLow, 0.38);
      assert.strictEqual(st.axles[0].left.nodeId, 'C3_9FA080');
      assert.strictEqual(st.axles[0].right.nodeId, 'C3_9F6FE8');
      assert.strictEqual(st.axles[0].rxCount, 330);
      assert.strictEqual(st.axles[0].lostCount, 5);

      // 4) Unrecognized packet (e.g. ANOMALY_BURST JSON) returns 400 WITHOUT discarding queued ESP commands
      await fetch(`${base}/api/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'raw', cmd: 'status' }),
      });
      const badResp = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ packet_type: 'ANOMALY_BURST', severity: 'YELLOW', _source: 'logger' }),
      });
      assert.strictEqual(badResp.status, 400);
      assert.deepStrictEqual((await badResp.json()).commands, []);

      // Next valid packet still receives the queued 'status' command!
      const okAck = await (await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'techbit_time', utc: 1796565601, _source: 'logger' }),
      })).json();
      assert.ok(okAck.commands.includes('status'));

      // 5) skipQueue prevents duplicate command queueing when client already sent directly
      await fetch(`${base}/api/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'config', config: { logMode: 'features' }, skipQueue: true }),
      });
      const afterSkip = await (await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'techbit_time', utc: 1796565602, _source: 'logger' }),
      })).json();
      assert.deepStrictEqual(afterSkip.commands, []);

      // 6) techbit_main_v2 ingests 4 wheels + sd flag cleanly
      res = await fetch(`${base}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: 'techbit_main_v2',
          deviceId: 'M2_112233',
          fw: '2.4.0-mvp',
          role: 'trailer',
          asset: 'TL_042',
          sd: true,
          axles: [
            { slot: 3, tL: 42.0, tR: 43.0, vL: 1.1, vR: 1.2, kL: 3.0, kR: 3.1, hfL: 0.25, hfR: 0.26 },
          ],
          _source: 'logger',
        }),
      });
      assert.strictEqual(res.status, 200);
      st = await (await fetch(`${base}/api/state`)).json();
      assert.strictEqual(st.axles[2].left.online, true);
      assert.strictEqual(st.axles[2].right.online, true);
      assert.strictEqual(st.s3Master.sdMounted, true);

      // 7) logger_disconnect returns source.mode to waiting
      await fetch(`${base}/api/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'logger_disconnect' }),
      });
      st = await (await fetch(`${base}/api/state`)).json();
      assert.strictEqual(st.source.mode, 'waiting');
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });

  await test('13. Only this computer\'s own page may use the server: foreign Host or Origin gets 403 and changes nothing', async () => {
    assert.strictEqual(getListenHost({}), '127.0.0.1');
    assert.strictEqual(getListenHost({ WORKBENCH_HOST: '0.0.0.0' }), '0.0.0.0');

    const ctx = await startServer();
    try {
      const refused = [
        { Origin: 'http://example.com' },
        { Origin: 'https://example.com:5050' },
        { Origin: 'null' },
        { Origin: '' },
        { Origin: 'http://localhost.example.com' },
        { Origin: 'http://localhost:5050.example.com' },
        { Origin: 'http://localhost@example.com' },
        { Origin: 'http://192.168.1.20:5050' },
        { Host: 'example.com' },
        { Host: 'example.com:5050' },
        { Host: 'localhost.example.com:5050' },
        { Host: '127.0.0.1.example.com' },
        { Host: '192.168.1.20:5050' },
      ];
      for (const headers of refused) {
        const label = JSON.stringify(headers);
        const cmd = await post(ctx.port, '/api/command', { action: 'raw', cmd: 'status' }, { 'Content-Type': 'text/plain', ...headers });
        assert.strictEqual(cmd.status, 403, `POST command with ${label}`);
        assert.strictEqual((await post(ctx.port, '/api/dataset/start', {}, headers)).status, 403, `start with ${label}`);
        assert.strictEqual((await post(ctx.port, '/api/telemetry', makeAxlePacket(1), headers)).status, 403, `telemetry with ${label}`);
        for (const p of ['/', '/api/state', '/api/events', '/api/dataset/export/X']) {
          const res = await request(ctx.port, { path: p, headers });
          assert.strictEqual(res.status, 403, `GET ${p} with ${label}`);
          assert.ok(!res.text.includes('config'), 'A refused request must not carry state');
        }
        assert.strictEqual((await request(ctx.port, { method: 'DELETE', path: '/api/dataset/session/X', headers })).status, 403);
      }
      assert.strictEqual(ctx.datasetRecorder.active, false);
      assert.strictEqual(ctx.sourceMeta.packetCount, 0);
      // No queued command from the refused requests reaches the board
      const ack = await post(ctx.port, '/api/telemetry', { type: 'techbit_time', utc: 1, _source: 'serial' });
      assert.deepStrictEqual(ack.json.commands, []);

      // The page itself (all loopback names) and the Vite dev server, which rewrites Host but keeps its own Origin
      const allowed = [
        { Host: `localhost:${ctx.port}`, Origin: `http://localhost:${ctx.port}` },
        { Host: `127.0.0.1:${ctx.port}`, Origin: `http://127.0.0.1:${ctx.port}` },
        { Host: `[::1]:${ctx.port}`, Origin: `http://[::1]:${ctx.port}` },
        { Host: 'localhost:5050', Origin: 'http://localhost:5173' },
        { Host: 'localhost' },
      ];
      for (const headers of allowed) {
        const label = JSON.stringify(headers);
        const cmd = await post(ctx.port, '/api/command', { action: 'reset' }, headers);
        assert.strictEqual(cmd.status, 200, `POST command with ${label}`);
        assert.strictEqual(cmd.headers['access-control-allow-origin'], undefined);
        const sse = await request(ctx.port, { path: '/api/events', headers, firstChunk: true });
        assert.strictEqual(sse.status, 200, `SSE with ${label}`);
        assert.ok(sse.text.startsWith('data: {'));
        assert.strictEqual(sse.headers['access-control-allow-origin'], undefined);
      }
      // No other page may show the workbench in a frame, neither from here nor from the Vite dev server
      for (const p of ['/', '/index.html', '/dataset']) {
        const page = await request(ctx.port, { path: p });
        assert.strictEqual(page.status, 200);
        assert.strictEqual(page.headers['x-frame-options'], 'DENY', p);
      }
      const { resolveConfig } = await import('vite');
      const viteConfig = await resolveConfig({ root: __dirname, logLevel: 'silent' }, 'serve');
      assert.strictEqual(viteConfig.server.headers['X-Frame-Options'], 'DENY');

      const preflight = await request(ctx.port, { method: 'OPTIONS', path: '/api/command' });
      assert.strictEqual(preflight.headers['access-control-allow-origin'], undefined);

      // Closed to the network, so the page must not advertise LAN addresses
      const state = await request(ctx.port, { path: '/api/state' });
      assert.deepStrictEqual(state.json.source.wifiUrls, []);
    } finally {
      await ctx.close();
    }
  });

  await test('14. WORKBENCH_HOST mode: a board on the network may only push telemetry and gets no commands or state back', async () => {
    const ctx = await startServer();
    let remote = '192.168.1.77';
    // The connection really comes from 127.0.0.1; the test only substitutes the address the server sees
    ctx.server.on('connection', (socket) => {
      const address = remote;
      Object.defineProperty(socket, 'remoteAddress', { get: () => address });
    });
    try {
      for (const address of ['192.168.1.77', '::ffff:10.0.0.5', 'fe80::1']) {
        remote = address;
        for (const p of ['/', '/index.html', '/api/state', '/api/events', '/api/export.csv', '/api/dataset/export/X', '/api/telemetry']) {
          assert.strictEqual((await request(ctx.port, { path: p })).status, 403, `GET ${p} from ${address}`);
        }
        for (const p of ['/api/command', '/api/dataset/start', '/api/dataset/stop', '/api/dataset/mark', '//x/api/telemetry']) {
          assert.strictEqual((await post(ctx.port, p, { action: 'raw', cmd: 'status' })).status, 403, `POST ${p} from ${address}`);
        }
        assert.strictEqual((await request(ctx.port, { method: 'DELETE', path: '/api/dataset/session/X' })).status, 403);
        assert.strictEqual((await post(ctx.port, '/api/telemetry', makeAxlePacket(1), { Origin: 'http://example.com' })).status, 403);
      }

      remote = '127.0.0.1';
      assert.strictEqual((await post(ctx.port, '/api/command', { action: 'raw', cmd: 'status' })).status, 200);

      remote = '192.168.1.77';
      const pushed = await post(ctx.port, '/api/telemetry', { ...makeAxlePacket(1), _source: 'serial' }, { Host: '192.168.1.20:5050' });
      assert.strictEqual(pushed.status, 200);
      assert.deepStrictEqual(pushed.json, { ok: true });
      assert.strictEqual(ctx.engine.axles[0].left.online, true);
      assert.strictEqual(ctx.sourceMeta.mode, 'wifi');
      assert.deepStrictEqual((await post(ctx.port, '/api/telemetry', { type: 'unknown' })).json, { ok: false });

      // The queued command is still there for the owner's own page
      remote = '::ffff:127.0.0.1';
      const ack = await post(ctx.port, '/api/telemetry', { type: 'techbit_time', utc: 1, _source: 'serial' });
      assert.deepStrictEqual(ack.json.commands, ['status']);
    } finally {
      await ctx.close();
    }
  });

  await test('15. A board command is one line: control characters are refused before anything is applied, page commands still work', async () => {
    const ctx = await startServer();
    try {
      const before = { tractor: ctx.engine.tractorId, version: ctx.engine.config.configVersion };
      const bad = [
        { action: 'raw', cmd: 'status\nreboot' },
        { action: 'raw', cmd: 'status\rreboot' },
        { action: 'raw', cmd: 'status\u0000' + 'x' },
        { action: 'raw', cmd: 'status\u001b[2J' },
        { action: 'raw', cmd: 'status\u0085reboot' },
        { action: 'config', config: { vehicleClass: 'truck', tractorId: 'TR_1\nreboot' } },
        { action: 'config', config: { trailerId: 'TL_1\nreboot' } },
        { action: 'assign_node', nodeId: 'C3_1\nreboot', slot: 2 },
      ];
      for (const body of bad) {
        assert.strictEqual((await post(ctx.port, '/api/command', body)).status, 400, JSON.stringify(body));
      }
      assert.strictEqual(ctx.engine.tractorId, before.tractor);
      assert.strictEqual(ctx.engine.config.configVersion, before.version);
      assert.strictEqual(ctx.engine.nodeIdToSlot.size, 0);

      const cfg = `cfg ${JSON.stringify({ temp_warn_c: 70, vib_warn_rms: 3.5, auto_baseline_enabled: true })}`;
      const good = [
        [{ action: 'raw', cmd: cfg }, cfg],
        [{ action: 'raw', cmd: ' status \n' }, 'status'],
        [{ action: 'relearn' }, 'relearn'],
        [{ action: 'config', config: { vehicleClass: 'truck' } }, 'vehicle truck', 'tractor TR_001'],
        [{ action: 'config', config: { logMode: 'raw_adc' } }, 'log raw'],
        [{ action: 'config', config: { tractorId: 'ВС 1234 АА' } }, 'tractor ВС 1234 АА'],
        [{ action: 'config', config: { trailerId: 'TL_077' } }, 'trailer TL_077'],
        [{ action: 'assign_node', nodeId: 'C3_4A1F2C', slot: 2, side: 'L' }, 'map C3_4A1F2C 2 L'],
      ];
      for (const [body] of good) {
        assert.strictEqual((await post(ctx.port, '/api/command', body)).status, 200, JSON.stringify(body));
      }
      const ack = await post(ctx.port, '/api/telemetry', { type: 'techbit_time', utc: 1, _source: 'serial' });
      assert.deepStrictEqual(ack.json.commands, good.flatMap(([, ...cmds]) => cmds));
    } finally {
      await ctx.close();
    }
  });

  await test('16. A malformed URL gets 400, an exception gets 500, and the server keeps running', async () => {
    const ctx = await startServer({ disableTimers: false });
    const realConsoleError = console.error;
    const reported = [];
    const unhandled = [];
    const onUnhandled = (err) => unhandled.push(err);
    process.on('unhandledRejection', onUnhandled);
    console.error = (err) => reported.push(err.message);
    try {
      const malformed = [
        { path: '//' },
        { path: '/api/dataset/export/%' },
        { method: 'DELETE', path: '/api/dataset/session/%' },
        { method: 'PATCH', path: '/api/dataset/session/%', body: {} },
        { method: 'POST', path: '/api/command', body: 'null' },
        { method: 'POST', path: '/api/dataset/start', body: 'null' },
        { method: 'POST', path: '/api/telemetry', body: '{' },
      ];
      for (const opts of malformed) {
        const res = await Promise.race([
          request(ctx.port, opts),
          new Promise((resolve) => setTimeout(() => resolve({ status: 'no answer' }), 1000)),
        ]);
        assert.strictEqual(res.status, 400, JSON.stringify(opts));
      }

      ctx.engine.exportGroundTruthCsv = () => {
        throw new Error('broken export');
      };
      const failed = await request(ctx.port, { path: '/api/export.csv' });
      assert.strictEqual(failed.status, 500);
      assert.ok(!failed.text.includes('broken export'));

      const realUpdate = ctx.engine.update;
      ctx.engine.update = () => {
        throw new Error('broken tick');
      };
      await waitFor(() => reported.includes('broken tick') || unhandled.length > 0, 'the tick to fail');
      ctx.engine.update = realUpdate;

      assert.strictEqual((await request(ctx.port, { path: '/api/state' })).status, 200);
      assert.deepStrictEqual(unhandled, []);
    } finally {
      console.error = realConsoleError;
      process.off('unhandledRejection', onUnhandled);
      await ctx.close();
    }
  });

  await test('17. A recording survives a killed process: the draft is saved while recording and recovered on the next start', async () => {
    const dir = makeTempDir();
    const child = spawn(
      process.execPath,
      [
        '-e',
        `const { createServer } = require(${JSON.stringify(path.join(__dirname, 'server.js'))});
         const { server } = createServer({ datasetsDir: ${JSON.stringify(dir)}, draftSaveMs: 150 });
         server.listen(0, '127.0.0.1', () => console.log(server.address().port));`,
      ],
      { stdio: ['ignore', 'pipe', 'inherit'] }
    );
    const exited = new Promise((resolve) => child.once('exit', resolve));
    let ctx = null;
    try {
      const port = Number(await new Promise((resolve) => child.stdout.once('data', (d) => resolve(String(d)))));
      await post(port, '/api/command', { action: 'config', config: { logMode: 'raw_adc' } });
      await post(port, '/api/command', { action: 'simulator', enabled: true, scenario: 'smooth' });
      const started = await post(port, '/api/dataset/start', { vehicle_model: 'Hyundai Santa Fe', fault_label: 'BEARING_WEAR_EARLY' });
      const id = started.json.passport.session_id;
      const draft = path.join(dir, `${id}.part`);
      await waitFor(() => fs.existsSync(draft) && JSON.parse(fs.readFileSync(draft, 'utf-8')).samples.length >= 3, 'a draft with samples');
      assert.ok(!fs.existsSync(path.join(dir, `${id}.json`)), 'The unfinished recording must not look like a finished one');
      child.kill('SIGKILL');
      await exited;
      const saved = JSON.parse(fs.readFileSync(draft, 'utf-8'));
      fs.writeFileSync(`${draft}.tmp`, '{"passport":{');

      ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
      const state = await request(ctx.port, { path: '/api/state' });
      assert.strictEqual(state.json.dataset.active, false);
      assert.strictEqual(state.json.dataset.sessions.length, 1);
      const session = state.json.dataset.sessions[0];
      assert.strictEqual(session.session_id, id);
      assert.strictEqual(session.sample_count, saved.samples.length);
      assert.strictEqual(session.fault_label, 'BEARING_WEAR_EARLY');
      assert.strictEqual(session.has_raw, true);
      assert.deepStrictEqual(fs.readdirSync(dir).sort(), [`${id}.csv`, `${id}.json`, `${id}_raw.csv`]);
      const file = JSON.parse(fs.readFileSync(path.join(dir, `${id}.json`), 'utf-8'));
      assert.strictEqual(file.passport.recovered, true);
      assert.deepStrictEqual(file.samples, saved.samples);
    } finally {
      child.kill('SIGKILL');
      if (ctx) await ctx.close();
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  await test('18. A normal stop leaves only the finished files, and no session can be overwritten by a new one', async () => {
    const dir = makeTempDir();
    let ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
    try {
      const start = (body) => post(ctx.port, '/api/dataset/start', body);
      const stop = () => post(ctx.port, '/api/dataset/stop');
      const frame = () => post(ctx.port, '/api/telemetry', { ...makeAxlePacket(1), _source: 'serial' });

      assert.strictEqual((await start({ session_id: 'RUN_A' })).status, 200);
      await frame();
      // More samples than one serialization portion: the draft must still be complete and in order
      const { samples } = ctx.datasetRecorder.current;
      for (let i = 0; i < 250; i++) samples.push({ ...samples[0], speed_kmh: i });
      await ctx.saveRecordingDraft();
      assert.deepStrictEqual(fs.readdirSync(dir), ['RUN_A.part']);
      assert.deepStrictEqual(JSON.parse(fs.readFileSync(path.join(dir, 'RUN_A.part'), 'utf-8')).samples, samples);

      // A second start must not throw away the recording in progress
      assert.strictEqual((await start({ session_id: 'RUN_B' })).status, 409);
      assert.strictEqual((await start({})).status, 409);
      assert.strictEqual(ctx.datasetRecorder.current.passport.session_id, 'RUN_A');

      // Stop while a draft is still being written: the late draft must not come back
      const lateDraft = ctx.saveRecordingDraft();
      assert.strictEqual((await stop()).json.sampleCount, 251);
      await lateDraft;
      assert.deepStrictEqual(fs.readdirSync(dir).sort(), ['RUN_A.csv', 'RUN_A.json']);
      const original = fs.readFileSync(path.join(dir, 'RUN_A.json'), 'utf-8');

      assert.strictEqual((await start({ session_id: 'RUN_A' })).status, 409);
      assert.strictEqual(ctx.datasetRecorder.active, false);
      assert.strictEqual(fs.readFileSync(path.join(dir, 'RUN_A.json'), 'utf-8'), original);

      // Automatic names skip the ones already on disk, also after a restart with a gap in the numbering
      const ids = [];
      for (let i = 0; i < 3; i++) {
        ids.push((await start({})).json.passport.session_id);
        await stop();
      }
      assert.strictEqual(new Set(ids).size, 3);
      assert.strictEqual((await request(ctx.port, { method: 'DELETE', path: `/api/dataset/session/${ids[0]}` })).status, 200);
      assert.strictEqual((await request(ctx.port, { method: 'DELETE', path: '/api/dataset/session/RUN_A' })).status, 200);
      await ctx.close();
      ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
      const next = (await start({})).json.passport.session_id;
      assert.ok(!ids.slice(1).includes(next), `${next} would overwrite a saved session`);

      // A draft older than the finished file is only a leftover
      await stop();
      fs.writeFileSync(path.join(dir, `${next}.part`), JSON.stringify({ passport: { session_id: next }, samples: [] }));
      fs.utimesSync(path.join(dir, `${next}.part`), 1000, 1000);
      fs.writeFileSync(path.join(dir, 'BROKEN.part'), '{"passport":');
      const finished = fs.readFileSync(path.join(dir, `${next}.json`), 'utf-8');
      await ctx.close();
      ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
      assert.ok(!fs.existsSync(path.join(dir, `${next}.part`)));
      assert.strictEqual(fs.readFileSync(path.join(dir, `${next}.json`), 'utf-8'), finished);
      assert.ok(fs.existsSync(path.join(dir, 'BROKEN.part')), 'An unreadable draft stays for manual recovery');
    } finally {
      await ctx.close();
      fs.rmSync(dir, { recursive: true, force: true });
    }

    // persistDatasets: false writes nothing at all
    const memoryDir = makeTempDir();
    const memoryOnly = await startServer({ datasetsDir: memoryDir });
    try {
      await post(memoryOnly.port, '/api/dataset/start', {});
      await memoryOnly.saveRecordingDraft();
      await post(memoryOnly.port, '/api/dataset/stop');
      assert.deepStrictEqual(fs.readdirSync(memoryDir), []);
    } finally {
      await memoryOnly.close();
      fs.rmSync(memoryDir, { recursive: true, force: true });
    }
  });

  await test('19. IP polling: only http to a private IPv4 address, no redirects, limited size and time, no page content in the error', async () => {
    const hits = [];
    const board = http.createServer((req, res) => {
      hits.push(req.url);
      if (req.url === '/redirect') {
        res.writeHead(302, { Location: '/private' });
        res.end();
      } else if (req.url === '/private') {
        res.end('SECRET-PIN=4821');
      } else if (req.url === '/big') {
        res.end(JSON.stringify({ ...makeAxlePacket(1), pad: 'x'.repeat(200000) }));
      } else if (req.url === '/slow') {
        res.write('{"type":"techbit_c3_node",');
      } else {
        res.end(JSON.stringify(makeAxlePacket(1)));
      }
    });
    await new Promise((resolve) => board.listen(0, '127.0.0.1', resolve));
    const boardHost = `127.0.0.1:${board.address().port}`;
    const ctx = await startServer({ disableTimers: false });
    const poll = (url) => post(ctx.port, '/api/command', { action: 'ip_poll', url });
    try {
      const refused = [
        'https://192.168.1.50/api/telemetry',
        'http://example.com/',
        'http://8.8.8.8/',
        '8.8.8.8',
        'http://169.254.169.254/',
        'http://0.0.0.0:5050/',
        'http://172.32.0.1/',
        'http://192.168.1.50.example.com/',
        'http://192.168.1.50@example.com/',
        'http://user:pass@192.168.1.50/',
        'http://[::1]:5050/',
        'file:///etc/hosts',
        'esp32.local',
        'http',
      ];
      for (const url of refused) {
        assert.strictEqual((await poll(url)).status, 400, url);
        assert.strictEqual(ctx.sourceMeta.espPollUrl, null, url);
        assert.strictEqual(ctx.sourceMeta.mode, 'waiting', url);
      }

      for (const page of ['redirect', 'private', 'big', 'slow']) {
        await poll(null);
        hits.length = 0;
        assert.strictEqual((await poll(`http://${boardHost}/${page}`)).status, 200);
        // The second request shows that the failed one, even an answer that never ends, did not block polling
        await waitFor(() => ctx.sourceMeta.espPollError && hits.length > 1, `a poll error and a repeated poll for ${page}`);
        const state = await request(ctx.port, { path: '/api/state' });
        assert.ok(!state.text.includes('SECRET'), 'Page content must not reach the state');
        assert.ok(hits.every((url) => url === `/${page}`), `Unexpected requests: ${hits}`);
        assert.strictEqual(ctx.sourceMeta.packetCount, 0);
      }

      // The form of the page: a bare address, here with a port
      const accepted = await poll(boardHost);
      assert.strictEqual(accepted.json.state.source.espPollUrl, `http://${boardHost}/api/telemetry`);
      await waitFor(() => ctx.sourceMeta.packetCount > 0, 'a polled packet');
      assert.strictEqual(ctx.sourceMeta.espPollError, null);
      assert.strictEqual(ctx.engine.axles[0].left.online, true);
      assert.strictEqual((await poll(null)).json.state.source.mode, 'waiting');
      for (const url of ['192.168.1.50', '10.0.0.7:8080', 'http://172.20.10.3/api/telemetry']) {
        assert.strictEqual((await poll(url)).status, 200, url);
      }
      await poll(null);
    } finally {
      await ctx.close();
      board.closeAllConnections();
      await new Promise((resolve) => board.close(resolve));
    }
  });

  await test('20. Dataset files with an unsafe session_id are skipped, and nothing outside the datasets folder is touched', async () => {
    const root = makeTempDir();
    const dir = path.join(root, 'datasets');
    const outside = path.join(root, 'outside');
    fs.mkdirSync(dir);
    fs.mkdirSync(outside);
    fs.writeFileSync(path.join(outside, 'notes.json'), '{"keep":"me"}');
    const save = (file, id, note = '') =>
      fs.writeFileSync(
        path.join(dir, file),
        JSON.stringify({ passport: { session_id: id, mechanic_notes: note }, samples: [] })
      );
    save('OWN.json', 'OWN', 'original');
    save('x_colleague.json', '../outside/notes');
    save('absolute.json', path.join(outside, 'notes'));
    save('spaces.json', 'a b');
    save('number.json', 7);
    save('z_copy.json', 'OWN', 'copy under another name');
    save('renamed.json', 'RENAMED');
    fs.writeFileSync(path.join(dir, 'half.json'), '{"passport":');

    const ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
    try {
      const state = await request(ctx.port, { path: '/api/state' });
      const loaded = state.json.dataset.sessions;
      assert.deepStrictEqual(loaded.map((s) => s.session_id).sort(), ['OWN', 'RENAMED']);
      assert.strictEqual(loaded.find((s) => s.session_id === 'OWN').mechanic_notes, 'original');

      // Even if such an id got into memory, no path is built from it
      ctx.datasetRecorder.savedSessions.push({ passport: { session_id: '../outside/notes' }, samples: [] });
      const target = `/api/dataset/session/${encodeURIComponent('../outside/notes')}`;
      await request(ctx.port, { method: 'PATCH', path: target, body: { mechanic_notes: 'x' } });
      await request(ctx.port, { method: 'DELETE', path: target });
      assert.deepStrictEqual(fs.readdirSync(outside), ['notes.json']);
      assert.strictEqual(fs.readFileSync(path.join(outside, 'notes.json'), 'utf-8'), '{"keep":"me"}');

      // Normal edit and delete keep working
      const own = '/api/dataset/session/OWN';
      assert.strictEqual((await request(ctx.port, { method: 'PATCH', path: own, body: { mechanic_notes: 'edited' } })).status, 200);
      assert.strictEqual(JSON.parse(fs.readFileSync(path.join(dir, 'OWN.json'), 'utf-8')).passport.mechanic_notes, 'edited');
      assert.strictEqual((await request(ctx.port, { method: 'DELETE', path: own })).status, 200);
      assert.ok(!fs.existsSync(path.join(dir, 'OWN.json')) && !fs.existsSync(path.join(dir, 'OWN.csv')));
    } finally {
      await ctx.close();
      fs.rmSync(root, { recursive: true, force: true });
    }
  });

  await test('21. The started program listens on this computer only when WORKBENCH_HOST is not set', async () => {
    // A copy in a temporary folder, so that the program does not open the real datasets/
    const dir = makeTempDir();
    for (const file of ['server.js', 'v2_engine.js']) fs.copyFileSync(path.join(__dirname, file), path.join(dir, file));
    const hook = path.join(dir, 'report-address.js');
    fs.writeFileSync(
      hook,
      `const { Server } = require('net');
       const { listen } = Server.prototype;
       Server.prototype.listen = function (...args) {
         this.once('listening', () => process.send(this.address()));
         return listen.apply(this, args);
       };`
    );
    const probe = http.createServer();
    await new Promise((resolve) => probe.listen(0, '127.0.0.1', resolve));
    const { port } = probe.address();
    await new Promise((resolve) => probe.close(resolve));

    const env = { ...process.env, PORT: String(port) };
    delete env.WORKBENCH_HOST;
    const child = fork(path.join(dir, 'server.js'), [], { env, execArgv: ['--require', hook], silent: true });
    const exited = new Promise((resolve) => child.once('exit', resolve));
    try {
      const address = await Promise.race([
        new Promise((resolve) => child.once('message', resolve)),
        exited.then((code) => assert.fail(`The program stopped with code ${code}`)),
      ]);
      assert.deepStrictEqual(address, { address: '127.0.0.1', family: 'IPv4', port });
      assert.strictEqual((await request(port, { path: '/api/state' })).status, 200);
    } finally {
      child.kill('SIGKILL');
      await exited;
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  await test('22. A session whose files could not be written is never reported as saved', async () => {
    const root = makeTempDir();
    const dir = path.join(root, 'datasets');
    const ctx = await startServer({ persistDatasets: true, datasetsDir: dir });
    try {
      const frame = () => post(ctx.port, '/api/telemetry', { ...makeAxlePacket(1), _source: 'serial' });
      const lastLog = async () => (await request(ctx.port, { path: '/api/state' })).json.logs.at(-1).text;
      const edit = (id) => request(ctx.port, { method: 'PATCH', path: `/api/dataset/session/${id}`, body: { mechanic_notes: 'x' } });

      await post(ctx.port, '/api/dataset/start', { session_id: 'GOOD' });
      await frame();
      let stopped = await post(ctx.port, '/api/dataset/stop');
      assert.strictEqual(stopped.json.dataset.sessions[0].not_on_disk, false);
      assert.ok((await lastLog()).startsWith('Збережено GOOD'));

      await post(ctx.port, '/api/dataset/start', { session_id: 'LOST' });
      await frame();
      await ctx.saveRecordingDraft();
      await frame();
      // A file in place of the folder makes every write fail, for any user
      fs.renameSync(dir, `${dir}.away`);
      fs.writeFileSync(dir, '');
      stopped = await post(ctx.port, '/api/dataset/stop');
      assert.strictEqual(stopped.json.sampleCount, 2);
      assert.strictEqual(stopped.json.dataset.sessions[0].not_on_disk, true);
      assert.ok((await lastLog()).startsWith('НЕ записано на диск LOST: 2 кадрів'));
      const exported = await request(ctx.port, { path: '/api/dataset/export/LOST?format=json' });
      assert.strictEqual(exported.json.samples.length, 2);
      assert.strictEqual(exported.json.passport.not_on_disk, undefined);
      assert.strictEqual((await edit('GOOD')).json.dataset.sessions[1].not_on_disk, true);
      assert.ok((await lastLog()).includes('НЕ записано на диск'));

      // The mark goes away as soon as the files are written
      fs.rmSync(dir);
      fs.renameSync(`${dir}.away`, dir);
      assert.strictEqual((await edit('LOST')).json.dataset.sessions[0].not_on_disk, false);
      assert.strictEqual(JSON.parse(fs.readFileSync(path.join(dir, 'LOST.json'), 'utf-8')).samples.length, 2);
    } finally {
      await ctx.close();
      fs.rmSync(root, { recursive: true, force: true });
    }
  });

  console.log(`\nSummary: ${passed} passed, ${process.exitCode ? 'FAILURES PRESENT' : '0 failed'}\n`);
}

runAll();
