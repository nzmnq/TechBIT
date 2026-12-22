'use strict';

const assert = require('assert');
const { TechBitV2Engine } = require('./v2_engine');
const { createServer, generateV2SimPackets } = require('./server');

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

  console.log(`\nSummary: ${passed} passed, ${process.exitCode ? 'FAILURES PRESENT' : '0 failed'}\n`);
}

runAll();
