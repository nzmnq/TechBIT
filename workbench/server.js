'use strict';

const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');
const net = require('net');
const { RIG_PROFILES, LOG_MODES, TechBitV2Engine } = require('./v2_engine');

const DIST_DIR = path.join(__dirname, 'dist');
const DATASETS_DIR = path.join(__dirname, 'datasets');
const DATASET_ID_RE = /^[A-Za-z0-9_-]{1,120}$/;
const DRAFT_SAVE_MS = 30000;
const DRAFT_PORTION = 100;

const LOCAL_HOST_RE = /^(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$/i;
const LOCAL_ORIGIN_RE = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$/i;
const POLL_TIMEOUT_MS = 350;
const MAX_JSON_BYTES = 65536;

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

const SIM_SCENARIOS = [
  'smooth',
  'cobblestone',
  'pothole_clip',
  'brake_drag',
  'bearing_wear',
  'shadow_early',
  'link_loss',
  'sensor_fault',
  'brake_drag_p2l',
  'bearing_t2r',
  'bridge_loss',
  'sht40_vref_fault',
];

function normalizeScenario(s) {
  if (s === 'brake_drag_p2l') return 'brake_drag';
  if (s === 'bearing_t2r') return 'bearing_wear';
  if (s === 'bridge_loss') return 'link_loss';
  if (s === 'sht40_vref_fault') return 'sensor_fault';
  return SIM_SCENARIOS.includes(s) ? s : 'smooth';
}

function isPrivateLanIpv4(ip) {
  if (/^192\.168\./.test(ip) || /^10\./.test(ip)) return true;
  const m = ip.match(/^172\.(\d+)\./);
  return Boolean(m && Number(m[1]) >= 16 && Number(m[1]) <= 31);
}

function isLoopbackAddress(address) {
  const ip = String(address || '').replace(/^::ffff:/i, '');
  return ip === '::1' || (net.isIPv4(ip) && ip.startsWith('127.'));
}

// The workbench stays on this computer unless WORKBENCH_HOST opens it for boards that push over Wi-Fi.
function getListenHost(env = process.env) {
  return env.WORKBENCH_HOST || '127.0.0.1';
}

// A board command is one line of text
function assertSingleLine(value) {
  if (/\p{Cc}/u.test(String(value ?? '').trim())) {
    throw new Error('Команда має бути одним рядком без керівних символів');
  }
}

// Only plain http to a private or loopback IPv4 address; anything else gives null.
function parsePollUrl(input) {
  const text = String(input).trim();
  let url;
  try {
    url = new URL(/^https?:/i.test(text) ? text : `http://${text}/api/telemetry`);
  } catch (_) {
    return null;
  }
  const ip = url.hostname;
  const isBoardAddress = net.isIPv4(ip) && (isPrivateLanIpv4(ip) || isLoopbackAddress(ip));
  return url.protocol === 'http:' && !url.username && !url.password && isBoardAddress ? url.href : null;
}

async function fetchPollJson(url) {
  const resp = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(POLL_TIMEOUT_MS) });
  if (!resp.ok) {
    await resp.body?.cancel();
    return { httpStatus: resp.status };
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of resp.body) {
    size += chunk.length;
    if (size > MAX_JSON_BYTES) throw new Error('Response too large');
    chunks.push(chunk);
  }
  return { json: JSON.parse(Buffer.concat(chunks).toString('utf-8')) };
}

function getLanUrls(port) {
  const ips = [];
  const nets = os.networkInterfaces();
  for (const name of Object.keys(nets)) {
    for (const info of nets[name] || []) {
      if (info.family === 'IPv4' && !info.internal) ips.push(info.address);
    }
  }
  ips.sort((a, b) => Number(isPrivateLanIpv4(b)) - Number(isPrivateLanIpv4(a)));
  return ips.map((ip) => `http://${ip}:${port}/api/telemetry`);
}

function buildSimSpectrum(rmsMv, domFreqHz, isRough, phase) {
  const bins = new Array(32).fill(0);
  for (let b = 0; b < 32; b++) {
    const fCenter = b * 140 + 70;
    const dist = Math.abs(fCenter - domFreqHz);
    const peak = dist < 170 ? (1 - dist / 180) * 1.6 : 0;
    const lowFloor = fCenter < 600 ? (isRough ? 0.62 : 0.34) : 0.07;
    const ripple = 0.86 + 0.14 * Math.sin(phase + b * 0.7);
    bins[b] = Number((rmsMv * (lowFloor + peak) * ripple).toFixed(1));
  }
  return bins;
}

function buildSimRawAdc(rmsMv, domFreqHz, kurtosis, isRough, phase, sampleCount = 256, sampleRateHz = 9000) {
  const out = new Array(sampleCount);
  const mvPerCount = 3300 / 4095;
  const ampCounts = (rmsMv * Math.SQRT2) / mvPerCount;
  const freq = Math.max(40, Number(domFreqHz) || 120);
  const hasImpulses = kurtosis > 4.8;

  for (let i = 0; i < sampleCount; i++) {
    const t = i / sampleRateHz;
    let sig = Math.sin(2 * Math.PI * freq * t + phase) * ampCounts * 0.78;
    sig += Math.sin(2 * Math.PI * (freq * 2.1) * t + phase * 1.7) * ampCounts * 0.22;
    if (isRough) {
      sig += Math.sin(2 * Math.PI * 165 * t + phase * 0.6) * ampCounts * 0.45;
    }
    // Bearing spall micro-impulses in raw 9 kHz frame
    if (hasImpulses && (i === 42 || i === 138 || i === 214)) {
      const spikeDir = i === 138 ? -1 : 1;
      sig += spikeDir * ampCounts * Math.min(3.2, (kurtosis - 3.0) * 0.65);
    }
    // Mild deterministic wideband floor
    const noise = Math.sin(i * 12.9898 + phase * 78.233) * 0.5 + Math.cos(i * 4.1414 + phase * 19.3) * 0.5;
    sig += noise * Math.max(4, ampCounts * 0.14);
    out[i] = Math.max(0, Math.min(4095, Math.round(2048 + sig)));
  }
  return out;
}

function generateV2SimPackets(rawScenario, elapsedMs, tickIdx, rigProfile = 'mvp_front', config = {}) {
  const scenario = normalizeScenario(rawScenario);
  const profile = RIG_PROFILES[rigProfile] || RIG_PROFILES.mvp_front;
  const slots = profile.slots;
  const isMvpFront = profile.id === 'mvp_front';
  const isFull10 = profile.id === 'full_10';
  const isCrossover = (config.vehicleClass || 'crossover') === 'crossover';
  const phase = tickIdx * 0.32;
  const packets = [];
  const nodeIds = ['C3_T1_FRONT', 'C3_T2_REAR', 'C3_P1_TRL', 'C3_P2_TRL', 'C3_P3_TRL'];

  const s3Cfg = config.moduleSensors?.s3Master || { mode: 's3_can_lte_led', link: 'can_500k' };
  const flCfg = config.moduleSensors?.frontLeft || { vib: config.vibSensorType || 'piezo_mcp6002', temp: config.tempSensorType || 'sht40' };
  const frCfg = config.moduleSensors?.frontRight || { vib: config.vibSensorType || 'piezo_mcp6002', temp: config.tempSensorType || 'sht40' };

  if (profile.hasBridge && scenario !== 'link_loss') {
    packets.push({
      type: 'techbit_trailer_bridge',
      mcu: 'SIM_ESP32-C3',
      trailerId: 'TL_042',
      paired: true,
      rssi: Math.round(-54 + Math.sin(phase) * 3),
      seq: tickIdx,
      nodeCount: 3,
      canRx: tickIdx * 6,
    });
  }

  packets.push({
    type: 'techbit_s3_master',
    mcu: 'SIM_ESP32-S3',
    deviceId: isMvpFront ? 'S3_MASTER_MVP' : 'S3_A1B2C3',
    fw: '2.3.0-mvp',
    tractorId: isCrossover ? 'SANTA_FE_MVP' : 'TR_001',
    trailerId: profile.hasBridge ? 'TL_042' : '',
    bleActive: s3Cfg.mode === 's3_ble_bridge',
    lteOnline: s3Cfg.mode !== 's3_usb_bench',
    sdMounted: true,
    sdEvents: 12,
    canRx: tickIdx * slots.length * 2,
    timeSet: true,
    pendingQueue: 0,
  });

  const brakeSlot = isFull10 ? 4 : 1;
  const brakeRight = !isFull10;
  const bearingSlot = isMvpFront ? 1 : 2;
  const bearingRight = !isMvpFront;
  const potholeSlot = isFull10 ? 4 : 1;
  const shadowSlot = isFull10 ? 3 : 1;
  const shadowRight = !isFull10;
  const shtFaultSlot = isFull10 ? 4 : 1;

  // Realistic base vibration scale: quiet Hyundai Santa Fe (~0.48 mm/s) vs 40t Truck (~1.15 mm/s)
  const baseV = isCrossover ? 0.48 : 1.15;

  for (const slot of slots) {
    if (scenario === 'link_loss') {
      if (isFull10 && slot >= 3) continue;
      if (!isFull10 && slot === 1 && elapsedMs > 1200) continue;
    }

    const leftTempType = slot === 1 ? flCfg.temp : (config.tempSensorType || 'sht40');
    const rightTempType = slot === 1 ? frCfg.temp : (config.tempSensorType || 'sht40');

    const jL = 0.94 + 0.06 * Math.sin(phase + slot * 1.1);
    const jR = 0.94 + 0.06 * Math.cos(phase + slot * 1.4);

    let vL = baseV * jL;
    let vR = (baseV + 0.02) * jR;
    let pL = vL * 2.6;
    let pR = vR * 2.6;
    let cL = 2.65;
    let cR = 2.62;
    let kL = 3.05 + 0.15 * Math.sin(phase);
    let kR = 3.08 + 0.15 * Math.cos(phase);
    let hfL = 0.23;
    let hfR = 0.24;
    let tL = 31.5 + slot * 0.5;
    let tR = 31.8 + slot * 0.5;
    let rhL = 42.0 + slot;
    let rhR = 42.5 + slot;
    let shtOkL = leftTempType !== 'ntc';
    let shtOkR = rightTempType !== 'ntc';
    let vrefL = 1650 + Math.sin(phase + slot) * 7;
    let vrefR = 1648 + Math.cos(phase + slot) * 7;
    let fL = 230 + slot * 10;
    let fR = 235 + slot * 10;
    let clipL = false;
    let clipR = false;
    let rough = false;

    if (scenario === 'cobblestone') {
      rough = true;
      const cobbleScale = isCrossover ? 2.85 : 4.6;
      vL = (cobbleScale + slot * 0.1) * jL;
      vR = (cobbleScale + 0.08 + slot * 0.1) * jR;
      pL = vL * 3.1;
      pR = vR * 3.1;
      cL = 3.15;
      cR = 3.12;
      kL = 3.5;
      kR = 3.55;
      hfL = 0.28;
      hfR = 0.29;
      fL = 285;
      fR = 290;
    } else if (scenario === 'pothole_clip') {
      const cyc = elapsedMs % 5000;
      if (slot === potholeSlot && cyc >= 700 && cyc < 1100) {
        vL = isCrossover ? 3.2 : 5.9;
        pL = vL * 5.8;
        cL = 6.2;
        kL = 8.4;
        hfL = 0.26; // Road impact stays low-frequency (< 600 Hz), NOT bearing HF resonance!
        clipL = true;
        fL = 380;
      }
    } else if (scenario === 'brake_drag') {
      if (slot === brakeSlot) {
        const ramp = Math.min(1.0, elapsedMs / 9000);
        if (brakeRight) {
          tR = 58.0 + ramp * 44.0;
          vR = (isCrossover ? 1.8 + ramp * 1.9 : 3.9 + ramp * 2.6) * jR;
          pR = vR * 2.9;
          kR = 4.6 + ramp * 2.1;
          hfR = 0.62 + ramp * 0.16;
          fR = 3420;
        } else {
          tL = 58.0 + ramp * 44.0;
          vL = (isCrossover ? 1.8 + ramp * 1.9 : 3.9 + ramp * 2.6) * jL;
          pL = vL * 2.9;
          kL = 4.6 + ramp * 2.1;
          hfL = 0.62 + ramp * 0.16;
          fL = 3420;
        }
      }
    } else if (scenario === 'bearing_wear') {
      if (slot === bearingSlot) {
        // Demonstrates Domain-Invariant ML: on Santa Fe, RMS is only ~1.55 mm/s (below truck 3.5!),
        // yet Kurtosis (7.1) + HF Energy (0.69) + Z-score catch the bearing spall cleanly!
        const wornV = isCrossover ? 1.55 : 4.65;
        if (bearingRight) {
          tR = isCrossover ? 44.5 : 62.5;
          vR = wornV * jR;
          pR = vR * 3.45;
          cR = 3.45;
          kR = 7.15;
          hfR = 0.69;
          fR = 1480;
        } else {
          tL = isCrossover ? 44.5 : 62.5;
          vL = wornV * jL;
          pL = vL * 3.45;
          cL = 3.45;
          kL = 7.15;
          hfL = 0.69;
          fL = 1480;
        }
      }
    } else if (scenario === 'shadow_early') {
      if (slot === shadowSlot) {
        const driftV = isCrossover ? 0.92 : 2.25;
        if (shadowRight) {
          tR = 44.5;
          vR = driftV * jR;
          kR = 4.4;
          hfR = 0.48;
          fR = 960;
        } else {
          tL = 44.5;
          vL = driftV * jL;
          kL = 4.4;
          hfL = 0.48;
          fL = 960;
        }
      }
    } else if (scenario === 'sensor_fault') {
      if (slot === 1) vrefL = 780.0;
      if (slot === shtFaultSlot) {
        shtOkL = false;
        rhR = 92.4;
      }
    }

    const mvL = Number((vL / 0.045).toFixed(1));
    const mvR = Number((vR / 0.045).toFixed(1));
    const includeRaw = config.logMode === 'raw_adc';

    packets.push({
      type: 'techbit_c3_node',
      mcu: 'SIM_ESP32-C3',
      nodeId: nodeIds[slot - 1],
      slot,
      fromTrailer: slot >= 3,
      logMode: config.logMode || 'features_fft',
      sampleRateHz: 9000,
      tsMs: elapsedMs,
      left: {
        rmsMv: mvL,
        rmsMmS: Number(vL.toFixed(2)),
        peakMmS: Number(pL.toFixed(2)),
        crest: Number(cL.toFixed(2)),
        kurtosis: Number(kL.toFixed(2)),
        hfEnergy: Number(hfL.toFixed(3)),
        bandLow: Number(Math.max(0.05, 1.0 - hfL).toFixed(3)),
        tonality: Number((hfL > 0.5 ? 5.8 : 1.6).toFixed(2)),
        dcOffsetMv: Number(vrefL.toFixed(1)),
        fDomHz: Math.round(fL),
        clip: clipL,
        tempC: Number(tL.toFixed(1)),
        rh: leftTempType === 'ntc' ? null : Number(rhL.toFixed(1)),
        shtOk: shtOkL,
        spectrum: buildSimSpectrum(mvL, fL, rough, phase + slot),
        ...(includeRaw ? { rawAdc: buildSimRawAdc(mvL, fL, kL, rough, phase + slot) } : {}),
      },
      right: {
        rmsMv: mvR,
        rmsMmS: Number(vR.toFixed(2)),
        peakMmS: Number(pR.toFixed(2)),
        crest: Number(cR.toFixed(2)),
        kurtosis: Number(kR.toFixed(2)),
        hfEnergy: Number(hfR.toFixed(3)),
        bandLow: Number(Math.max(0.05, 1.0 - hfR).toFixed(3)),
        tonality: Number((hfR > 0.5 ? 5.8 : 1.6).toFixed(2)),
        dcOffsetMv: Number(vrefR.toFixed(1)),
        fDomHz: Math.round(fR),
        clip: clipR,
        tempC: Number(tR.toFixed(1)),
        rh: rightTempType === 'ntc' ? null : Number(rhR.toFixed(1)),
        shtOk: shtOkR,
        spectrum: buildSimSpectrum(mvR, fR, rough, phase + slot + 2),
        ...(includeRaw ? { rawAdc: buildSimRawAdc(mvR, fR, kR, rough, phase + slot + 2) } : {}),
      },
      i2c: {
        sda: 8,
        scl: 9,
        addr: leftTempType === 'ntc' && rightTempType === 'ntc' ? 'NTC' : shtOkL ? '0x44' : 'ERR',
        err: leftTempType === 'ntc' && rightTempType === 'ntc' ? 0 : shtOkL ? 0 : 2,
      },
      can: { ready: true, tx: tickIdx * 2, err: 0 },
    });
  }

  return packets;
}

function readJsonBody(req, maxBytes = MAX_JSON_BYTES) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > maxBytes) {
        reject(new Error('Payload too large'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf-8').trim();
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (_) {
        reject(new Error('Invalid JSON'));
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, statusCode, data) {
  res.writeHead(statusCode, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
}

function sendFile(res, filePath, contentType) {
  // No other page may show the workbench in a frame and collect clicks on its buttons
  res.writeHead(200, { 'Content-Type': contentType, 'X-Frame-Options': 'DENY' });
  fs.createReadStream(filePath)
    .on('error', () => res.destroy())
    .pipe(res);
}

function sessionSamplesToCsv(session) {
  const samples = session.samples || [];
  const hasFft = samples.some(
    (s) =>
      (Array.isArray(s.spectrum_L) && s.spectrum_L.length === 32) ||
      (Array.isArray(s.spectrum_R) && s.spectrum_R.length === 32)
  );

  const baseCols = [
    'session_id',
    'condition',
    'fault_label',
    'vehicle_class',
    'log_mode',
    'ts_utc',
    'speed_kmh',
    'event_tag',
    'slot',
    'rms_L',
    'rms_R',
    'peak_L',
    'peak_R',
    'crest_L',
    'crest_R',
    'kurtosis_L',
    'kurtosis_R',
    'hf_energy_L',
    'hf_energy_R',
    'fdom_L',
    'fdom_R',
    'temp_L',
    'temp_R',
    'delta_temp',
    'ratio_vib',
    'z_L',
    'z_R',
  ];

  if (hasFft) {
    for (let i = 0; i < 32; i++) baseCols.push(`spec_L_${i}`);
    for (let i = 0; i < 32; i++) baseCols.push(`spec_R_${i}`);
  }

  const header = baseCols.join(',');
  const p = session.passport;
  const rows = samples.map((s) => {
    const row = [
      p.session_id,
      p.condition,
      p.fault_label,
      p.vehicle_class,
      s.log_mode || p.log_mode || 'features',
      s.ts_utc,
      s.speed_kmh,
      s.event_tag || 'NONE',
      s.slot,
      s.rms_L,
      s.rms_R,
      s.peak_L,
      s.peak_R,
      s.crest_L,
      s.crest_R,
      s.kurtosis_L,
      s.kurtosis_R,
      s.hf_energy_L,
      s.hf_energy_R,
      s.fdom_L,
      s.fdom_R,
      s.temp_L,
      s.temp_R,
      s.delta_temp,
      s.ratio_vib,
      s.z_L,
      s.z_R,
    ];
    if (hasFft) {
      const spL = Array.isArray(s.spectrum_L) && s.spectrum_L.length === 32 ? s.spectrum_L : new Array(32).fill('');
      const spR = Array.isArray(s.spectrum_R) && s.spectrum_R.length === 32 ? s.spectrum_R : new Array(32).fill('');
      for (let i = 0; i < 32; i++) row.push(spL[i]);
      for (let i = 0; i < 32; i++) row.push(spR[i]);
    }
    return row.join(',');
  });
  return [header, ...rows].join('\n');
}

function sessionRawWaveformToCsv(session) {
  const header = [
    'session_id',
    'frame_idx',
    'sample_idx',
    'ts_utc',
    'slot',
    'event_tag',
    'speed_kmh',
    'sample_rate_hz',
    'adc_L',
    'mv_L',
    'adc_R',
    'mv_R',
  ].join(',');
  const lines = [header];
  const mvPerCount = 3300 / 4095;
  const sid = session.passport.session_id;
  let frameIdx = 0;

  for (const s of session.samples || []) {
    const hasL = Array.isArray(s.raw_adc_L) && s.raw_adc_L.length > 0;
    const hasR = Array.isArray(s.raw_adc_R) && s.raw_adc_R.length > 0;
    if (!hasL && !hasR) continue;
    const n = Math.max(hasL ? s.raw_adc_L.length : 0, hasR ? s.raw_adc_R.length : 0);
    const fsHz = s.raw_sample_rate_hz || 9000;
    for (let i = 0; i < n; i++) {
      const aL = hasL && i < s.raw_adc_L.length ? s.raw_adc_L[i] : '';
      const aR = hasR && i < s.raw_adc_R.length ? s.raw_adc_R[i] : '';
      const mvL = aL === '' ? '' : ((aL - 2048) * mvPerCount).toFixed(2);
      const mvR = aR === '' ? '' : ((aR - 2048) * mvPerCount).toFixed(2);
      lines.push(
        `${sid},${frameIdx},${i},${s.ts_utc},${s.slot},${s.event_tag || 'NONE'},${s.speed_kmh},${fsHz},${aL},${mvL},${aR},${mvR}`
      );
    }
    frameIdx += 1;
  }
  return lines.join('\n');
}

function logModeToEspCommand(mode) {
  if (mode === 'features') return 'log features';
  if (mode === 'raw_adc') return 'log raw';
  return 'log fft';
}

function logModeLabelUk(mode) {
  if (mode === 'features') return 'Оброблені (Хмара)';
  if (mode === 'raw_adc') return 'Сирі + Ознаки (RAW 9 кГц)';
  return 'Ознаки + FFT 32 (СТО)';
}

function createServer(options = {}) {
  const engine = new TechBitV2Engine(options.engineConfig || {});
  const sseClients = new Set();
  const pendingEspCommands = [];
  const rawLogs = [];
  const persistDatasets = options.persistDatasets !== false;
  const datasetsDir = path.resolve(options.datasetsDir || DATASETS_DIR);

  const sourceMeta = {
    mode: 'waiting',
    lastPacketAt: null,
    packetCount: 0,
    packetsWindow: 0,
    packetsPerSec: 0,
    senderIp: null,
    simScenario: 'smooth',
    simStartedAt: null,
    simTick: 0,
    espPollUrl: null,
    espPollError: null,
  };

  // ML Dataset Recorder state (Hyundai Santa Fe + STO BEFORE/AFTER protocol)
  const datasetRecorder = {
    active: false,
    sessionSeq: 0,
    startedAtMs: null,
    speedKmh: 60,
    pendingEventTag: null,
    potholeMarks: 0,
    eventCounts: {},
    marksLog: [],
    roughRoadMode: false,
    roughRoadFrames: 0,
    fftFrames: 0,
    rawFrames: 0,
    modesUsed: new Set(),
    estimatedBytes: 0,
    current: null, // { passport, samples: [] }
    savedSessions: [], // [{ passport, samples }]
  };

  function datasetPath(id, suffix) {
    const target = path.join(datasetsDir, `${id}${suffix}`);
    if (typeof id !== 'string' || !DATASET_ID_RE.test(id) || path.dirname(target) !== datasetsDir) {
      throw new Error('Некоректний session_id');
    }
    return target;
  }

  // Sessions whose latest version could not be written and exists only in memory
  const unsavedSessions = new WeakSet();

  function persistSessionFiles(session) {
    if (!persistDatasets || !session?.passport?.session_id) return false;
    try {
      fs.mkdirSync(datasetsDir, { recursive: true });
      const id = session.passport.session_id;
      const jsonPath = datasetPath(id, '.json');
      fs.writeFileSync(`${jsonPath}.tmp`, JSON.stringify(session, null, 2), 'utf-8');
      fs.renameSync(`${jsonPath}.tmp`, jsonPath);
      fs.writeFileSync(datasetPath(id, '.csv'), sessionSamplesToCsv(session), 'utf-8');
      if ((session.passport.raw_frames || 0) > 0) {
        fs.writeFileSync(datasetPath(id, '_raw.csv'), sessionRawWaveformToCsv(session), 'utf-8');
      }
      unsavedSessions.delete(session);
      return true;
    } catch (err) {
      unsavedSessions.add(session);
      addLog('DATASET', `Не вдалося записати файли сесії: ${err.message}`);
      return false;
    }
  }

  function loadPersistedSessions() {
    if (!persistDatasets) return;
    try {
      if (!fs.existsSync(datasetsDir)) return;
      const names = fs.readdirSync(datasetsDir);
      const files = names
        .filter((f) => f.endsWith('.json'))
        .sort()
        .reverse()
        .slice(0, 20);
      for (const file of files) {
        try {
          const fullPath = path.join(datasetsDir, file);
          const stat = fs.statSync(fullPath);
          if (stat.size > 20 * 1024 * 1024) continue;
          const parsed = JSON.parse(fs.readFileSync(fullPath, 'utf-8'));
          if (!parsed?.passport?.session_id || !Array.isArray(parsed.samples)) continue;
          const ownName = path.basename(datasetPath(parsed.passport.session_id, '.json'));
          // A copy under another name must not replace the session that already owns this id
          if (ownName !== file && names.includes(ownName)) throw new Error(`такий session_id уже має ${ownName}`);
          datasetRecorder.savedSessions.push(parsed);
        } catch (err) {
          addLog('DATASET', `Файл ${file} пропущено: ${err.message}`);
        }
      }
      datasetRecorder.sessionSeq = datasetRecorder.savedSessions.length;
    } catch (_) {}
  }

  // The recording in progress is kept as <id>.part, so a crash costs seconds and not the whole drive.
  // Samples are serialized in portions: a large RAW recording must not hold up live telemetry.
  let draftSaving = false;

  async function saveRecordingDraft() {
    const session = datasetRecorder.current;
    if (!persistDatasets || !session || draftSaving) return;
    draftSaving = true;
    let tmpPath = null;
    try {
      const { passport, samples } = buildRecordedSession();
      const snapshot = samples.slice();
      const draftPath = datasetPath(passport.session_id, '.part');
      await fs.promises.mkdir(datasetsDir, { recursive: true });
      tmpPath = `${draftPath}.tmp`;
      const file = await fs.promises.open(tmpPath, 'w');
      try {
        await file.appendFile(`{"passport":${JSON.stringify(passport)},"samples":[`);
        for (let i = 0; i < snapshot.length; i += DRAFT_PORTION) {
          const portion = JSON.stringify(snapshot.slice(i, i + DRAFT_PORTION)).slice(1, -1);
          await file.appendFile(i > 0 ? `,${portion}` : portion);
        }
        await file.appendFile(']}');
        await file.sync();
      } finally {
        await file.close();
      }
      // The recording may have been stopped meanwhile; its final files are already written then
      if (datasetRecorder.current === session) fs.renameSync(tmpPath, draftPath);
    } catch (err) {
      addLog('DATASET', `Не вдалося зберегти чернетку запису: ${err.message}`);
    } finally {
      if (tmpPath) await fs.promises.rm(tmpPath, { force: true }).catch(() => {});
      draftSaving = false;
    }
  }

  function removeDraft(id) {
    try {
      fs.rmSync(datasetPath(id, '.part'), { force: true });
    } catch (_) {}
  }

  function recoverDrafts() {
    if (!persistDatasets) return;
    let files = [];
    try {
      files = fs.readdirSync(datasetsDir);
    } catch (_) {}
    for (const file of files) {
      try {
        if (/\.(json|part)\.tmp$/.test(file)) fs.unlinkSync(path.join(datasetsDir, file));
        if (!file.endsWith('.part')) continue;
        const id = file.slice(0, -'.part'.length);
        const draftPath = datasetPath(id, '.part');
        const finalPath = datasetPath(id, '.json');
        const finished =
          fs.existsSync(finalPath) && fs.statSync(finalPath).mtimeMs >= fs.statSync(draftPath).mtimeMs;
        if (!finished) {
          const session = JSON.parse(fs.readFileSync(draftPath, 'utf-8'));
          if (session?.passport?.session_id !== id || !Array.isArray(session.samples)) continue;
          session.passport.recovered = true;
          if (!persistSessionFiles(session)) continue;
          datasetRecorder.savedSessions = [
            session,
            ...datasetRecorder.savedSessions.filter((s) => s.passport.session_id !== id),
          ].slice(0, 20);
          addLog('DATASET', `Відновлено незавершений запис ${id}: ${session.samples.length} кадрів`);
        }
        removeDraft(id);
      } catch (err) {
        addLog('DATASET', `Чернетку ${file} не вдалося відновити, файл залишено: ${err.message}`);
      }
    }
  }

  loadPersistedSessions();

  function addLog(tag, text) {
    rawLogs.push({
      ts: new Date().toISOString(),
      tag,
      text: String(text).slice(0, 320),
    });
    if (rawLogs.length > 80) rawLogs.shift();
  }

  function queueEspCommand(cmd) {
    const clean = String(cmd || '').trim();
    if (!clean) return;
    assertSingleLine(clean);
    pendingEspCommands.push({ cmd: clean, createdAt: Date.now() });
    if (pendingEspCommands.length > 16) pendingEspCommands.shift();
    addLog('CMD->ESP', clean);
  }

  function popEspCommands() {
    const now = Date.now();
    const out = [];
    while (pendingEspCommands.length > 0) {
      const item = pendingEspCommands.shift();
      if (now - item.createdAt <= 12000) out.push(item.cmd);
    }
    return out;
  }

  function captureDatasetFrame(nowMs) {
    if (!datasetRecorder.active || !datasetRecorder.current) return;
    const profile = engine.getProfileMeta();
    const tag = datasetRecorder.pendingEventTag;
    datasetRecorder.pendingEventTag = null;
    const mode = engine.config.logMode || 'features_fft';

    for (const ax of engine.axles) {
      if (!ax.online || !profile.slots.includes(ax.slot)) continue;
      datasetRecorder.modesUsed.add(mode);

      const autoTag =
        ax.lastReason === 'POTHOLE_GUARD'
          ? 'AUTO_POTHOLE'
          : datasetRecorder.roughRoadMode
            ? 'ROUGH_ROAD'
            : ax.lastReason === 'COBBLESTONE_FILTERED'
              ? 'AUTO_ROUGH_ROAD'
              : 'NONE';
      const eventTag = tag || autoTag;
      if (eventTag === 'ROUGH_ROAD') datasetRecorder.roughRoadFrames += 1;

      const sample = {
        ts_utc: new Date(nowMs).toISOString(),
        log_mode: mode,
        speed_kmh: datasetRecorder.speedKmh,
        event_tag: eventTag,
        slot: ax.key,
        rms_L: Number(ax.left.rmsMmS.toFixed(3)),
        rms_R: Number(ax.right.rmsMmS.toFixed(3)),
        peak_L: Number(ax.left.peakMmS.toFixed(2)),
        peak_R: Number(ax.right.peakMmS.toFixed(2)),
        crest_L: Number(ax.left.crest.toFixed(2)),
        crest_R: Number(ax.right.crest.toFixed(2)),
        kurtosis_L: Number(ax.left.kurtosis.toFixed(2)),
        kurtosis_R: Number(ax.right.kurtosis.toFixed(2)),
        hf_energy_L: Number(ax.left.hfEnergy.toFixed(3)),
        hf_energy_R: Number(ax.right.hfEnergy.toFixed(3)),
        fdom_L: Math.round(ax.left.fDomHz || 0),
        fdom_R: Math.round(ax.right.fDomHz || 0),
        temp_L: Number((ax.left.tempC ?? 0).toFixed(1)),
        temp_R: Number((ax.right.tempC ?? 0).toFixed(1)),
        delta_temp: Number(ax.tempDeltaC.toFixed(1)),
        ratio_vib: Number(ax.vibRatio.toFixed(2)),
        z_L: Number(ax.left.baseline.lastZScore.toFixed(2)),
        z_R: Number(ax.right.baseline.lastZScore.toFixed(2)),
      };

      let frameBytes = 240;
      if (mode === 'features_fft' || mode === 'raw_adc') {
        sample.spectrum_L = (ax.left.spectrum || []).map((v) => Number((Number(v) || 0).toFixed(1)));
        sample.spectrum_R = (ax.right.spectrum || []).map((v) => Number((Number(v) || 0).toFixed(1)));
        datasetRecorder.fftFrames += 1;
        frameBytes += 380;
      }

      if (mode === 'raw_adc') {
        const hasL = Array.isArray(ax.left.rawAdc) && ax.left.rawAdc.length > 0;
        const hasR = Array.isArray(ax.right.rawAdc) && ax.right.rawAdc.length > 0;
        sample.raw_sample_rate_hz = ax.left.rawSampleRateHz || ax.right.rawSampleRateHz || 9000;
        sample.raw_adc_L = hasL ? ax.left.rawAdc.slice() : null;
        sample.raw_adc_R = hasR ? ax.right.rawAdc.slice() : null;
        if (hasL || hasR) {
          datasetRecorder.rawFrames += 1;
          frameBytes += 2600;
        }
      }

      datasetRecorder.current.samples.push(sample);
      datasetRecorder.estimatedBytes += frameBytes;

      const maxSamples = datasetRecorder.rawFrames > 0 ? 1500 : 6000;
      if (datasetRecorder.current.samples.length > maxSamples) {
        datasetRecorder.current.samples.shift();
      }
    }
  }

  function isSessionIdTaken(id) {
    if (datasetRecorder.savedSessions.some((s) => s.passport.session_id === id)) return true;
    return (
      persistDatasets &&
      ['.json', '.csv', '_raw.csv', '.part'].some((suffix) => fs.existsSync(datasetPath(id, suffix)))
    );
  }

  function conflict(message) {
    return Object.assign(new Error(message), { statusCode: 409 });
  }

  function startDatasetSession(passportInput = {}) {
    if (datasetRecorder.active) throw conflict('Запис уже триває — спершу зупиніть його');
    const now = new Date();
    const day = now.toISOString().slice(0, 10).replace(/-/g, '_');
    let cleanId;
    if (passportInput.session_id) {
      cleanId = String(passportInput.session_id).replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 120);
      if (isSessionIdTaken(cleanId)) throw conflict(`Сесія ${cleanId} вже існує`);
    } else {
      do {
        datasetRecorder.sessionSeq += 1;
        cleanId = `STO_${day}_${String(datasetRecorder.sessionSeq).padStart(3, '0')}`;
      } while (isSessionIdTaken(cleanId));
    }

    if (passportInput.log_mode && LOG_MODES.includes(passportInput.log_mode)) {
      engine.updateConfig({ logMode: passportInput.log_mode });
      queueEspCommand(logModeToEspCommand(passportInput.log_mode));
    }

    const activeLogMode = engine.config.logMode || 'features_fft';

    const passport = {
      session_id: cleanId,
      vehicle_class: passportInput.vehicle_class || engine.config.vehicleClass || 'crossover',
      vehicle_model: passportInput.vehicle_model || 'Hyundai Santa Fe',
      wheel_diameter_inch: Number(passportInput.wheel_diameter_inch || 18),
      condition: passportInput.condition === 'AFTER_REPAIR' ? 'AFTER_REPAIR' : 'BEFORE_REPAIR',
      fault_label: passportInput.fault_label || 'HEALTHY_BASELINE',
      fault_wheel: passportInput.fault_wheel || 'AXLE1_RIGHT',
      paired_session_id: passportInput.paired_session_id || '',
      log_mode: activeLogMode,
      sampling_rate_hz: Number(passportInput.sampling_rate_hz || 9000),
      sensor_model: passportInput.sensor_model || 'Piezo_MCP6002_BAT54S_GY-SHT40',
      mount_type: passportInput.mount_type || 'knuckle_bracket',
      ambient_temp_c: Number(passportInput.ambient_temp_c ?? 12),
      road_notes: passportInput.road_notes || 'asphalt 40/60/80 kmh + potholes',
      mechanic_notes: passportInput.mechanic_notes || '',
      started_at_utc: now.toISOString(),
    };

    datasetRecorder.active = true;
    datasetRecorder.startedAtMs = Date.now();
    datasetRecorder.speedKmh = Number(passportInput.speed_kmh ?? 60);
    datasetRecorder.pendingEventTag = null;
    datasetRecorder.potholeMarks = 0;
    datasetRecorder.eventCounts = {};
    datasetRecorder.marksLog = [];
    datasetRecorder.roughRoadFrames = 0;
    datasetRecorder.fftFrames = 0;
    datasetRecorder.rawFrames = 0;
    datasetRecorder.modesUsed = new Set([activeLogMode]);
    datasetRecorder.estimatedBytes = 0;
    datasetRecorder.current = { passport, samples: [] };
    addLog(
      'DATASET',
      `Старт запису ${cleanId} (${passport.vehicle_model} · ${passport.condition} · ${logModeLabelUk(activeLogMode)})`
    );
    return passport;
  }

  function buildRecordedSession() {
    return {
      passport: {
        ...datasetRecorder.current.passport,
        log_mode: engine.config.logMode || datasetRecorder.current.passport.log_mode,
        log_modes_used: Array.from(datasetRecorder.modesUsed),
        fft_frames: datasetRecorder.fftFrames,
        raw_frames: datasetRecorder.rawFrames,
        stopped_at_utc: new Date().toISOString(),
        sample_count: datasetRecorder.current.samples.length,
        pothole_marks: datasetRecorder.potholeMarks,
        rough_road_frames: datasetRecorder.roughRoadFrames,
      },
      samples: datasetRecorder.current.samples,
    };
  }

  function stopDatasetSession() {
    if (!datasetRecorder.active || !datasetRecorder.current) return null;
    const finished = buildRecordedSession();

    datasetRecorder.active = false;
    datasetRecorder.startedAtMs = null;
    datasetRecorder.roughRoadMode = false;
    datasetRecorder.pendingEventTag = null;
    datasetRecorder.potholeMarks = 0;
    datasetRecorder.roughRoadFrames = 0;
    datasetRecorder.eventCounts = {};
    datasetRecorder.marksLog = [];
    datasetRecorder.current = null;

    datasetRecorder.savedSessions.unshift(finished);
    if (datasetRecorder.savedSessions.length > 20) datasetRecorder.savedSessions.pop();

    if (persistSessionFiles(finished)) removeDraft(finished.passport.session_id);

    const summary = `${finished.passport.session_id}: ${finished.samples.length} кадрів (FFT: ${finished.passport.fft_frames}, RAW: ${finished.passport.raw_frames})`;
    addLog(
      'DATASET',
      unsavedSessions.has(finished)
        ? `НЕ записано на диск ${summary}. Сесія лише в пам'яті стенду: завантажте її файли до перезапуску`
        : `Збережено ${summary}`
    );
    return finished;
  }

  function applyPassportPatch(targetPassport, patch = {}) {
    if (!targetPassport || !patch || typeof patch !== 'object') return targetPassport;
    const strFields = [
      'vehicle_class',
      'vehicle_model',
      'fault_label',
      'fault_wheel',
      'paired_session_id',
      'sensor_model',
      'mount_type',
      'road_notes',
      'mechanic_notes',
    ];
    for (const k of strFields) {
      if (typeof patch[k] === 'string') targetPassport[k] = patch[k].trim().slice(0, 180);
    }
    if (patch.condition === 'BEFORE_REPAIR' || patch.condition === 'AFTER_REPAIR') {
      targetPassport.condition = patch.condition;
    }
    if (patch.wheel_diameter_inch !== undefined && Number.isFinite(Number(patch.wheel_diameter_inch))) {
      targetPassport.wheel_diameter_inch = Number(patch.wheel_diameter_inch);
    }
    if (patch.ambient_temp_c !== undefined && Number.isFinite(Number(patch.ambient_temp_c))) {
      targetPassport.ambient_temp_c = Number(patch.ambient_temp_c);
    }
    return targetPassport;
  }

  function getDatasetSnapshot() {
    return {
      active: datasetRecorder.active,
      logMode: engine.config.logMode || 'features_fft',
      sessionId: datasetRecorder.current?.passport?.session_id || null,
      startedAtUtc: datasetRecorder.current?.passport?.started_at_utc || null,
      elapsedSec: datasetRecorder.active && datasetRecorder.startedAtMs
        ? Math.floor((Date.now() - datasetRecorder.startedAtMs) / 1000)
        : 0,
      sampleCount: datasetRecorder.current?.samples?.length || 0,
      fftFrames: datasetRecorder.fftFrames,
      rawFrames: datasetRecorder.rawFrames,
      estimatedKb: Math.round(datasetRecorder.estimatedBytes / 1024),
      speedKmh: datasetRecorder.speedKmh,
      potholeMarks: datasetRecorder.potholeMarks,
      eventCounts: { ...datasetRecorder.eventCounts },
      marksLog: datasetRecorder.marksLog.slice(-12),
      roughRoadMode: datasetRecorder.roughRoadMode,
      roughRoadFrames: datasetRecorder.roughRoadFrames,
      passport: datasetRecorder.current?.passport || null,
      sessions: datasetRecorder.savedSessions.map((s) => ({
        session_id: s.passport.session_id,
        vehicle_model: s.passport.vehicle_model,
        vehicle_class: s.passport.vehicle_class,
        wheel_diameter_inch: s.passport.wheel_diameter_inch,
        condition: s.passport.condition,
        fault_label: s.passport.fault_label,
        fault_wheel: s.passport.fault_wheel,
        paired_session_id: s.passport.paired_session_id,
        ambient_temp_c: s.passport.ambient_temp_c,
        road_notes: s.passport.road_notes,
        mechanic_notes: s.passport.mechanic_notes,
        log_mode: s.passport.log_mode || 'features',
        log_modes_used: s.passport.log_modes_used || [s.passport.log_mode || 'features'],
        fft_frames: s.passport.fft_frames || 0,
        raw_frames: s.passport.raw_frames || 0,
        has_raw: (s.passport.raw_frames || 0) > 0,
        started_at_utc: s.passport.started_at_utc,
        sample_count: s.samples.length,
        pothole_marks: s.passport.pothole_marks || 0,
        rough_road_frames: s.passport.rough_road_frames || 0,
        not_on_disk: unsavedSessions.has(s),
      })),
    };
  }

  function ingestTelemetryObject(obj, sourceKind, senderLabel = null, slotOverride = null) {
    const now = Date.now();
    const ok = engine.ingestPacket(obj, now, slotOverride);
    if (ok) {
      if (sourceKind !== 'simulator' && sourceMeta.mode === 'simulator') {
        sourceMeta.mode = sourceKind;
        sourceMeta.simStartedAt = null;
        addLog('SYSTEM', `Живий пакет (${sourceKind}) автоматично вимкнув симулятор.`);
      } else if (sourceKind !== 'simulator' || sourceMeta.mode === 'simulator') {
        sourceMeta.mode = sourceKind;
      }
      sourceMeta.lastPacketAt = now;
      sourceMeta.packetCount += 1;
      sourceMeta.packetsWindow += 1;
      if (senderLabel) sourceMeta.senderIp = senderLabel;
    }
    return ok;
  }

  function buildStatePayload(port) {
    const now = Date.now();
    const snap = engine.getSnapshot(now);
    const activePort = port || 5050;
    return {
      ...snap,
      dataset: getDatasetSnapshot(),
      source: {
        ...sourceMeta,
        wifiUrls: isLoopbackAddress(server.address()?.address) ? [] : getLanUrls(activePort),
      },
      logs: rawLogs.slice(-40),
    };
  }

  function broadcastState(port) {
    if (sseClients.size === 0) return;
    const msg = `data: ${JSON.stringify(buildStatePayload(port))}\n\n`;
    for (const client of sseClients) {
      try {
        client.write(msg);
      } catch (_) {
        sseClients.delete(client);
      }
    }
  }

  // Only this computer's own page may use the workbench. A board on the network (WORKBENCH_HOST)
  // may push telemetry and nothing else; boards are not browsers, so they send no Origin.
  function isRequestAllowed(req, fromNetwork) {
    const { host, origin } = req.headers;
    if (origin !== undefined && !LOCAL_ORIGIN_RE.test(origin)) return false;
    if (fromNetwork) return req.method === 'POST' && req.url.split('?')[0] === '/api/telemetry';
    return LOCAL_HOST_RE.test(host || '');
  }

  async function handleRequest(req, res) {
    const fromNetwork = !isLoopbackAddress(req.socket.remoteAddress);
    const boundPort = server.address()?.port || 5050;
    if (!isRequestAllowed(req, fromNetwork)) {
      return sendJson(res, 403, {
        ok: false,
        error: `Стенд доступний лише на цьому комп'ютері: http://localhost:${boundPort}`,
      });
    }

    const urlObj = new URL(req.url, 'http://localhost');
    const pathname = urlObj.pathname;

    if (req.method === 'GET' && pathname === '/api/events') {
      const firstState = JSON.stringify(buildStatePayload(boundPort));
      res.writeHead(200, {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
        Connection: 'keep-alive',
      });
      sseClients.add(res);
      res.write(`data: ${firstState}\n\n`);
      req.on('close', () => sseClients.delete(res));
      return;
    }

    if (req.method === 'GET' && pathname === '/api/state') {
      return sendJson(res, 200, buildStatePayload(boundPort));
    }

    if (req.method === 'GET' && pathname === '/api/export.csv') {
      const csv = engine.exportGroundTruthCsv();
      res.writeHead(200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="techbit_v2_ground_truth.csv"',
      });
      res.end(csv);
      return;
    }

    // Dataset Recorder endpoints (Santa Fe + STO BEFORE/AFTER protocol)
    if (req.method === 'POST' && pathname === '/api/dataset/start') {
      try {
        const body = await readJsonBody(req);
        const passport = startDatasetSession(body);
        broadcastState(boundPort);
        return sendJson(res, 200, { ok: true, passport, dataset: getDatasetSnapshot() });
      } catch (err) {
        return sendJson(res, err.statusCode || 400, { ok: false, error: err.message });
      }
    }

    if (req.method === 'POST' && pathname === '/api/dataset/mark') {
      try {
        const body = await readJsonBody(req);
        if (body.speedKmh !== undefined && Number.isFinite(Number(body.speedKmh))) {
          datasetRecorder.speedKmh = Number(body.speedKmh);
          addLog('DATASET', `Швидкість поїздки -> ${datasetRecorder.speedKmh} км/год`);
        }
        if (typeof body.roughRoadMode === 'boolean') {
          datasetRecorder.roughRoadMode = body.roughRoadMode;
          addLog(
            'DATASET',
            `Режим «Яма на ямі» (дуже погана дорога) -> ${datasetRecorder.roughRoadMode ? 'УВІМКНЕНО' : 'ВИМКНЕНО'}`
          );
        }
        if (body.eventTag) {
          const cleanTag = String(body.eventTag).toUpperCase().slice(0, 24);
          datasetRecorder.pendingEventTag = cleanTag;
          if (cleanTag === 'POTHOLE') datasetRecorder.potholeMarks += 1;
          datasetRecorder.eventCounts[cleanTag] = (datasetRecorder.eventCounts[cleanTag] || 0) + 1;
          datasetRecorder.marksLog.push({
            id: `${Date.now()}-${datasetRecorder.marksLog.length}`,
            ts_utc: new Date().toISOString(),
            tag: cleanTag,
            speed_kmh: datasetRecorder.speedKmh,
          });
          if (datasetRecorder.marksLog.length > 30) datasetRecorder.marksLog.shift();
          addLog('DATASET', `Мітка події: ${cleanTag}`);
        }
        broadcastState(boundPort);
        return sendJson(res, 200, { ok: true, dataset: getDatasetSnapshot() });
      } catch (err) {
        return sendJson(res, 400, { ok: false, error: err.message });
      }
    }

    if (req.method === 'POST' && pathname === '/api/dataset/undo-mark') {
      const lastMark = datasetRecorder.marksLog.pop();
      if (lastMark) {
        if (datasetRecorder.pendingEventTag === lastMark.tag) {
          datasetRecorder.pendingEventTag = null;
        } else if (datasetRecorder.current?.samples?.length) {
          for (let i = datasetRecorder.current.samples.length - 1; i >= 0; i--) {
            if (datasetRecorder.current.samples[i].event_tag === lastMark.tag) {
              datasetRecorder.current.samples[i].event_tag = 'NONE';
              break;
            }
          }
        }
        if (lastMark.tag === 'POTHOLE') {
          datasetRecorder.potholeMarks = Math.max(0, datasetRecorder.potholeMarks - 1);
        }
        if (datasetRecorder.eventCounts[lastMark.tag]) {
          datasetRecorder.eventCounts[lastMark.tag] = Math.max(0, datasetRecorder.eventCounts[lastMark.tag] - 1);
        }
        addLog('DATASET', `Скасовано останню мітку: ${lastMark.tag}`);
      }
      broadcastState(boundPort);
      return sendJson(res, 200, { ok: Boolean(lastMark), dataset: getDatasetSnapshot() });
    }

    if (req.method === 'POST' && pathname === '/api/dataset/passport') {
      try {
        const body = await readJsonBody(req);
        if (datasetRecorder.current?.passport) {
          applyPassportPatch(datasetRecorder.current.passport, body);
          addLog('DATASET', `Оновлено паспорт активного запису ${datasetRecorder.current.passport.session_id}`);
          broadcastState(boundPort);
          return sendJson(res, 200, { ok: true, passport: datasetRecorder.current.passport, dataset: getDatasetSnapshot() });
        }
        return sendJson(res, 400, { ok: false, error: 'No active session' });
      } catch (err) {
        return sendJson(res, 400, { ok: false, error: err.message });
      }
    }

    if ((req.method === 'PATCH' || req.method === 'POST') && pathname.startsWith('/api/dataset/session/')) {
      try {
        const id = decodeURIComponent(pathname.slice('/api/dataset/session/'.length));
        const session = datasetRecorder.savedSessions.find((s) => s.passport.session_id === id);
        if (!session) return sendJson(res, 404, { ok: false, error: 'Session not found' });
        const body = await readJsonBody(req);
        applyPassportPatch(session.passport, body);
        persistSessionFiles(session);
        addLog('DATASET', `Оновлено збережену сесію ${id}${unsavedSessions.has(session) ? ', але зміни НЕ записано на диск' : ''}`);
        broadcastState(boundPort);
        return sendJson(res, 200, { ok: true, session: session.passport, dataset: getDatasetSnapshot() });
      } catch (err) {
        return sendJson(res, 400, { ok: false, error: err.message });
      }
    }

    if (req.method === 'DELETE' && pathname.startsWith('/api/dataset/session/')) {
      const id = decodeURIComponent(pathname.slice('/api/dataset/session/'.length));
      const idx = datasetRecorder.savedSessions.findIndex((s) => s.passport.session_id === id);
      if (idx === -1) return sendJson(res, 404, { ok: false, error: 'Session not found' });
      datasetRecorder.savedSessions.splice(idx, 1);
      if (persistDatasets) {
        for (const suffix of ['.json', '.csv', '_raw.csv', '.part']) {
          try {
            fs.rmSync(datasetPath(id, suffix), { force: true });
          } catch (_) {}
        }
      }
      addLog('DATASET', `Видалено сесію ${id}`);
      broadcastState(boundPort);
      return sendJson(res, 200, { ok: true, dataset: getDatasetSnapshot() });
    }

    if (req.method === 'POST' && pathname === '/api/dataset/stop') {
      const finished = stopDatasetSession();
      broadcastState(boundPort);
      return sendJson(res, 200, {
        ok: Boolean(finished),
        sessionId: finished?.passport?.session_id || null,
        sampleCount: finished?.samples?.length || 0,
        dataset: getDatasetSnapshot(),
      });
    }

    if (req.method === 'GET' && pathname.startsWith('/api/dataset/export/')) {
      const id = decodeURIComponent(pathname.slice('/api/dataset/export/'.length));
      const rawFmt = urlObj.searchParams.get('format') || 'json';
      const session = datasetRecorder.savedSessions.find((s) => s.passport.session_id === id);
      if (!session) return sendJson(res, 404, { ok: false, error: 'Session not found' });

      if (rawFmt === 'csv') {
        const csv = sessionSamplesToCsv(session);
        res.writeHead(200, {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': `attachment; filename="${id}.csv"`,
        });
        res.end(csv);
      } else if (rawFmt === 'raw') {
        const csv = sessionRawWaveformToCsv(session);
        res.writeHead(200, {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': `attachment; filename="${id}_raw_9khz.csv"`,
        });
        res.end(csv);
      } else {
        res.writeHead(200, {
          'Content-Type': 'application/json; charset=utf-8',
          'Content-Disposition': `attachment; filename="${id}.json"`,
        });
        res.end(JSON.stringify(session, null, 2));
      }
      return;
    }

    if (req.method === 'POST' && pathname === '/api/telemetry') {
      try {
        const body = await readJsonBody(req);
        const source = !fromNetwork && ['serial', 'logger'].includes(body._source) ? body._source : 'wifi';
        const slotOverride = body._slotOverride || null;
        const ok = ingestTelemetryObject(body, source, req.socket.remoteAddress, slotOverride);
        const now = Date.now();
        if (ok) {
          engine.update(now);
          captureDatasetFrame(now);
          broadcastState(boundPort);
        }
        if (fromNetwork) return sendJson(res, ok ? 200 : 400, { ok });
        return sendJson(res, ok ? 200 : 400, {
          ok,
          commands: ok ? popEspCommands() : [],
        });
      } catch (err) {
        return sendJson(res, 400, { ok: false, error: err.message });
      }
    }

    if (req.method === 'POST' && pathname === '/api/command') {
      try {
        const body = await readJsonBody(req);
        const { action } = body;

        // Everything that can become part of a board command, checked before any of it is applied
        [body.cmd, body.nodeId, body.config?.tractorId, body.config?.trailerId].forEach(assertSingleLine);

        if (action === 'reset') {
          engine.resetAlerts();
          addLog('CMD', 'Скинуто зафіксовані тривоги й лічильник ям.');
        } else if (action === 'relearn') {
          engine.resetBaselines();
          queueEspCommand('relearn');
          addLog('ML', 'Скинуто Auto-Baseline — система вчить нову норму авто.');
        } else if (action === 'clear') {
          engine.reset();
          sourceMeta.mode = 'waiting';
          sourceMeta.packetCount = 0;
          sourceMeta.simStartedAt = null;
          addLog('CMD', 'Стан стенду очищено.');
        } else if (action === 'mute') {
          const muted = engine.toggleMute();
          addLog('CMD', `Зумер кабіни: ${muted ? 'ВИМКНЕНО (MUTE)' : 'УВІМКНЕНО'}`);
        } else if (action === 'config' && body.config) {
          const prevProfile = engine.config.rigProfile;
          const prevVeh = engine.config.vehicleClass;
          const prevLogMode = engine.config.logMode;
          const prevTractor = engine.tractorId;
          const prevTrailer = engine.trailerId;
          engine.updateConfig(body.config);
          let loggedSpecific = false;
          if (body.config.vehicleClass && body.config.vehicleClass !== prevVeh) {
            if (!body.skipQueue) queueEspCommand(`vehicle ${engine.config.vehicleClass}`);
            addLog('ML', `Клас авто -> ${engine.config.vehicleClass === 'crossover' ? 'Кросовер (Hyundai Santa Fe)' : 'Фура 40 т'}`);
            loggedSpecific = true;
          }
          if (body.config.logMode && body.config.logMode !== prevLogMode) {
            if (!body.skipQueue) queueEspCommand(logModeToEspCommand(engine.config.logMode));
            addLog('LOGMODE', `Режим логів -> ${logModeLabelUk(engine.config.logMode)}`);
            loggedSpecific = true;
          }
          if (body.config.rigProfile && body.config.rigProfile !== prevProfile) {
            engine.resetAlerts();
            addLog('PROFILE', `Профіль стенду: ${engine.getProfileMeta().shortLabel}`);
            loggedSpecific = true;
          }
          if (!loggedSpecific) {
            addLog('CFG', `Оновлено конфігурацію v${engine.config.configVersion}`);
          }
          if (!body.skipQueue && engine.tractorId !== prevTractor) queueEspCommand(`tractor ${engine.tractorId}`);
          if (!body.skipQueue && engine.trailerId !== prevTrailer) queueEspCommand(`trailer ${engine.trailerId}`);
        } else if (action === 'assign_node' && body.nodeId && body.slot) {
          const slotNum = Number(body.slot);
          if (engine.assignSlot(body.nodeId, slotNum)) {
            const sideSuffix = body.side === 'L' || body.side === 'R' ? ` ${body.side}` : '';
            queueEspCommand(`map ${body.nodeId} ${slotNum}${sideSuffix}`);
            addLog('CFG', `Призначено датчик ${body.nodeId} -> вісь ${slotNum}${sideSuffix}`);
          }
        } else if (action === 'resolve_ticket') {
          const tkt = engine.resolveIncident(body.ticketId, body.resolutionCode);
          if (tkt) addLog('TICKET', `${tkt.ticket_id} закрито -> ${tkt.resolution_code}`);
        } else if (action === 'simulator') {
          if (body.enabled) {
            sourceMeta.mode = 'simulator';
            sourceMeta.simScenario = normalizeScenario(body.scenario);
            sourceMeta.simStartedAt = Date.now();
            sourceMeta.simTick = 0;
            if (engine.config.yellowConfirmSec === 60) {
              engine.updateConfig({ yellowConfirmSec: 6 });
            }
            addLog(
              'SIM',
              `Симулятор [${engine.config.vehicleClass}/${engine.getProfileMeta().shortLabel}]: ${sourceMeta.simScenario}`
            );
          } else {
            sourceMeta.mode = 'waiting';
            sourceMeta.simStartedAt = null;
            addLog('SIM', 'Симулятор зупинено.');
          }
        } else if (action === 'ip_poll') {
          if (body.url) {
            const pollUrl = parsePollUrl(body.url);
            if (!pollUrl) {
              throw new Error('Опитувати можна лише http-адресу плати в локальній мережі, наприклад 192.168.1.50');
            }
            sourceMeta.espPollUrl = pollUrl;
            sourceMeta.mode = 'ip_poll';
            sourceMeta.espPollError = null;
            addLog('POLL', `Опитування ${sourceMeta.espPollUrl}`);
          } else {
            sourceMeta.espPollUrl = null;
            sourceMeta.mode = 'waiting';
          }
        } else if (action === 'logger_disconnect') {
          if (sourceMeta.mode === 'logger') {
            sourceMeta.mode = 'waiting';
            addLog('LOGGER', 'Відключено від локального логера (127.0.0.1).');
          }
        } else if (action === 'raw' && body.cmd) {
          queueEspCommand(body.cmd);
        }

        engine.update(Date.now());
        broadcastState(boundPort);
        return sendJson(res, 200, { ok: true, state: buildStatePayload(boundPort) });
      } catch (err) {
        return sendJson(res, 400, { ok: false, error: err.message });
      }
    }

    const relPath = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
    const safePath = path.normalize(path.join(DIST_DIR, relPath));
    if (safePath.startsWith(DIST_DIR) && fs.existsSync(safePath) && fs.statSync(safePath).isFile()) {
      return sendFile(res, safePath, MIME_TYPES[path.extname(safePath)] || 'application/octet-stream');
    }

    const indexHtml = path.join(DIST_DIR, 'index.html');
    if (!pathname.startsWith('/api/') && !path.extname(pathname) && fs.existsSync(indexHtml)) {
      return sendFile(res, indexHtml, 'text/html; charset=utf-8');
    }

    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end(fs.existsSync(indexHtml) ? 'Not found' : 'Frontend bundle missing. Run: npm run build');
  }

  const server = http.createServer((req, res) => {
    handleRequest(req, res).catch((err) => {
      const badRequest = err instanceof URIError || err?.code === 'ERR_INVALID_URL';
      if (!badRequest) reportInternalError(err);
      if (res.headersSent) return res.destroy();
      sendJson(res, badRequest ? 400 : 500, { ok: false, error: badRequest ? 'Bad request' : 'Internal error' });
    });
  });

  server.once('listening', recoverDrafts);

  let lastInternalError = null;
  function reportInternalError(err) {
    // The 200 ms tick can repeat the same error; one record is enough
    if (err?.message === lastInternalError) return;
    lastInternalError = err?.message;
    console.error(err);
    addLog('ERR', `Внутрішня помилка стенду: ${err?.message}`);
  }

  let ppsTimer = null;
  let tickTimer = null;
  let draftTimer = null;
  let pollInFlight = false;

  if (!options.disableTimers) {
    ppsTimer = setInterval(() => {
      sourceMeta.packetsPerSec = sourceMeta.packetsWindow;
      sourceMeta.packetsWindow = 0;
    }, 1000);

    draftTimer = setInterval(saveRecordingDraft, options.draftSaveMs || DRAFT_SAVE_MS);

    const tick = async () => {
      const now = Date.now();
      const boundPort = server.address()?.port || 5050;

      if (sourceMeta.mode === 'simulator') {
        const elapsed = now - (sourceMeta.simStartedAt || now);
        sourceMeta.simTick += 1;
        const simPkts = generateV2SimPackets(
          sourceMeta.simScenario,
          elapsed,
          sourceMeta.simTick,
          engine.config.rigProfile,
          engine.config
        );
        for (const p of simPkts) {
          ingestTelemetryObject(p, 'simulator', 'SIMULATOR');
        }
      } else if (sourceMeta.mode === 'ip_poll' && sourceMeta.espPollUrl && !pollInFlight) {
        pollInFlight = true;
        try {
          const { httpStatus, json } = await fetchPollJson(sourceMeta.espPollUrl);
          if (httpStatus) {
            sourceMeta.espPollError = `HTTP ${httpStatus}`;
          } else if (json && json.status !== 'waiting') {
            ingestTelemetryObject(json, 'ip_poll', sourceMeta.espPollUrl);
            sourceMeta.espPollError = null;
          }
        } catch (_) {
          sourceMeta.espPollError = 'Плата не відповідає або надсилає дані не в тому форматі';
        } finally {
          pollInFlight = false;
        }
      }

      engine.update(now);
      captureDatasetFrame(now);
      broadcastState(boundPort);
    };
    tickTimer = setInterval(() => tick().catch(reportInternalError), 200);
  }

  server.on('close', () => {
    if (ppsTimer) clearInterval(ppsTimer);
    if (tickTimer) clearInterval(tickTimer);
    if (draftTimer) clearInterval(draftTimer);
    for (const c of sseClients) c.end();
    sseClients.clear();
  });

  return { server, engine, sourceMeta, ingestTelemetryObject, datasetRecorder, saveRecordingDraft };
}

if (require.main === module) {
  const PORT = Number(process.env.PORT) || 5050;
  const { server } = createServer();
  server.listen(PORT, getListenHost(), () => {
    console.log(`\n[TechBIT v2.3 ML & SPA Workbench] http://localhost:${PORT}`);
    const urls = isLoopbackAddress(server.address().address) ? [] : getLanUrls(PORT);
    if (urls.length > 0) {
      console.log(`[TechBIT Wi-Fi Telemetry Endpoint] ${urls.join(' | ')}`);
    }
  });
}

module.exports = { createServer, generateV2SimPackets, getListenHost };
