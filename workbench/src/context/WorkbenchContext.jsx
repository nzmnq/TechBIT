import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

export const WHEEL_CODES = [
  'T1-L', 'T1-R',
  'T2-L', 'T2-R',
  'P1-L', 'P1-R',
  'P2-L', 'P2-R',
  'P3-L', 'P3-R',
];

export const PROFILE_WHEEL_MAP = {
  mvp_front: ['T1-L', 'T1-R'],
  tractor_4: ['T1-L', 'T1-R', 'T2-L', 'T2-R'],
  full_10: WHEEL_CODES,
};

export const VIB_OPTIONS = [
  { value: 'piezo_mcp6002', label: "П'єзо MCP6002 + BAT54S", short: "П'єзо MCP6002" },
  { value: 'piezo_direct', label: "П'єзо прямий (ADC)", short: "П'єзо прямий" },
  { value: 'mems_imu', label: 'Акселерометр (MEMS/IMU)', short: 'MEMS / IMU' },
];

export const TEMP_OPTIONS = [
  { value: 'sht40', label: 'GY-SHT40 (I2C · RH%)', short: 'GY-SHT40' },
  { value: 'ntc', label: 'NTC 10k (ADC)', short: 'NTC 10k' },
  { value: 'dual', label: 'GY-SHT40 + NTC резерв', short: 'SHT40 + NTC' },
];

export const S3_MODE_OPTIONS = [
  { value: 's3_can_lte_led', label: 'CAN + LTE + Mini-LED', short: 'CAN + LTE + LED' },
  { value: 's3_usb_bench', label: 'USB / Wi-Fi Стенд', short: 'USB/Wi-Fi Стенд' },
  { value: 's3_ble_bridge', label: 'CAN + BLE 15м + Bridge', short: 'CAN + BLE + Bridge' },
];

export const S3_LINK_OPTIONS = [
  { value: 'can_500k', label: 'CAN 500 kbps (TJA/SN65)', short: 'CAN 500k' },
  { value: 'usb_direct', label: 'USB Serial (115200)', short: 'USB Direct' },
  { value: 'wifi_push', label: 'Wi-Fi HTTP Push JSON', short: 'Wi-Fi Push' },
];

export const REASON_LABELS = {
  NORMAL: 'Норма',
  TEMP_CRITICAL_BRAKE: 'Критичний перегрів гальма',
  TEMP_DELTA_HIGH: 'Різниця Л/П понад поріг',
  ML_BEARING_IMPULSE: 'Ознаки зносу підшипника',
  BASELINE_ZSCORE_DRIFT: 'Відхилення від норми колеса',
  VIB_ANOMALY_LOCAL: 'Вібрація одного колеса',
  COBBLESTONE_FILTERED: 'Бруківка (подавлено)',
  POTHOLE_GUARD: 'Удар у яму (подавлено)',
  SHADOW_EARLY_DRIFT: 'Ранній дрейф (тіньовий)',
  SENSOR_WEAK_SIGNAL: 'Слабкий сигнал датчика',
};

export const SEVERITY_LABELS = {
  STANDBY: 'Очікування',
  GREEN: 'Зелений',
  YELLOW: 'Жовтий',
  RED: 'Червоний',
  SHADOW: 'Тіньовий',
  OFFLINE: 'Немає зв’язку',
};

export const SOURCE_LABELS = {
  waiting: 'Порт не підключено',
  serial: 'USB · 115200',
  logger: 'Логер · 127.0.0.1',
  wifi: 'Wi-Fi Push',
  ip_poll: 'IP Опитування',
  simulator: 'Симулятор',
};

export const DEFAULT_LOGGER_URL = 'ws://127.0.0.1:8765/ws';

export function normalizeLoopbackWsUrl(raw) {
  const text = String(raw || '').trim() || DEFAULT_LOGGER_URL;
  let parsed;
  try {
    parsed = new URL(text);
  } catch (_) {
    return null;
  }
  if (parsed.protocol !== 'ws:' && parsed.protocol !== 'wss:') return null;
  if (parsed.username || parsed.password || parsed.hash || parsed.search) return null;
  const host = parsed.hostname.toLowerCase();
  if (host !== '127.0.0.1' && host !== 'localhost' && host !== '[::1]' && host !== '::1') {
    return null;
  }
  if (parsed.port !== '') {
    const portNum = Number(parsed.port);
    if (!Number.isInteger(portNum) || portNum < 1 || portNum > 65535) return null;
  }
  if (parsed.pathname !== '/ws' && parsed.pathname !== '/') return null;
  return parsed.toString();
}

export const RESOLUTION_OPTIONS = [
  { code: 'BRAKE_STUCK', label: 'Гальмо' },
  { code: 'BEARING_FAULT', label: 'Підшипник' },
  { code: 'TIRE_ISSUE', label: 'Шина' },
  { code: 'SENSOR_FAULT', label: 'Датчик' },
  { code: 'FALSE_POSITIVE', label: 'Хибна тривога' },
];

export const RESOLUTION_LABELS = {
  BRAKE_STUCK: 'Гальмо',
  BEARING_FAULT: 'Підшипник',
  TIRE_ISSUE: 'Шина',
  SENSOR_FAULT: 'Датчик',
  FALSE_POSITIVE: 'Хибна тривога',
  SHADOW_OBSERVATION: 'Тіньовий запис',
};

export const FAULT_OPTIONS = [
  { value: 'HEALTHY_BASELINE', label: 'Здорове авто (норма)' },
  { value: 'BEARING_WEAR_EARLY', label: 'Ранній знос підшипника' },
  { value: 'BEARING_WEAR_SEVERE', label: 'Сильний гул підшипника' },
  { value: 'BRAKE_CALIPER_STUCK', label: 'Підклинює супорт / гальмо' },
  { value: 'TIRE_UNBALANCE', label: 'Биття диска / шини' },
];

export function getFaultLabel(code) {
  return FAULT_OPTIONS.find((x) => x.value === code)?.label || code;
}

export function getVibShort(val) {
  return VIB_OPTIONS.find((x) => x.value === val)?.short || val;
}

export function getTempShort(val) {
  return TEMP_OPTIONS.find((x) => x.value === val)?.short || val;
}

export function getS3ModeShort(val) {
  return S3_MODE_OPTIONS.find((x) => x.value === val)?.short || val;
}

export function getS3LinkShort(val) {
  return S3_LINK_OPTIONS.find((x) => x.value === val)?.short || val;
}

export function fmtNum(val, digits = 1, fallback = '—') {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return fallback;
  const num = Number(val);
  const rounded = Math.abs(num) < Math.pow(10, -digits) * 0.5 ? 0 : num;
  return rounded.toFixed(digits);
}

export function fmtUaNum(val, digits = 1, fallback = '—') {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return fallback;
  const num = Number(val);
  const rounded = Math.abs(num) < Math.pow(10, -digits) * 0.5 ? 0 : num;
  return rounded.toFixed(digits).replace('.', ',');
}

export function fmtInt(val, fallback = '0') {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return fallback;
  return Math.round(Number(val)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}

export function fmtUtcTime(iso) {
  if (!iso) return '--:--:--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '--:--:--';
  return d.toISOString().slice(11, 19);
}

export function fmtUtcDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const dd = String(d.getUTCDate()).padStart(2, '0');
  const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
  return `${dd}.${mm} ${d.toISOString().slice(11, 19)}`;
}

export function severityToTagSev(sev) {
  if (sev === 'RED') return 'crit';
  if (sev === 'YELLOW') return 'warn';
  if (sev === 'GREEN') return 'ok';
  if (sev === 'SHADOW') return 'info';
  return 'off';
}

function getUsbPortLabel(port) {
  try {
    const info = port?.getInfo?.() || {};
    if (info.usbVendorId === 0x303a) return 'ESP32 USB';
    if (info.usbVendorId === 0x10c4) return 'CP210x';
    if (info.usbVendorId === 0x1a86) return 'CH340';
    if (info.usbVendorId === 0x0403) return 'FTDI';
  } catch (_) {}
  return 'USB';
}

const WorkbenchContext = createContext(null);

export function WorkbenchProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem('tb-theme');
      if (saved === 'dark' || saved === 'light') return saved;
    } catch (_) {}
    return 'light';
  });
  const [state, setState] = useState(null);
  const [sseConnected, setSseConnected] = useState(false);
  const [selectedWheel, setSelectedWheel] = useState('T1-L');
  const [chartsFrozen, setChartsFrozen] = useState(false);
  const [localLogs, setLocalLogs] = useState([]);
  const [simScenario, setSimScenario] = useState('smooth');
  const [serialSlots, setSerialSlots] = useState({ 1: 'auto', 2: 'T1-R' });
  const [serialMeta, setSerialMeta] = useState({
    1: { connected: false, rxCount: 0, label: 'USB' },
    2: { connected: false, rxCount: 0, label: 'USB' },
  });
  const [loggerUrl, setLoggerUrl] = useState(() => {
    try {
      const saved = localStorage.getItem('tb-logger-url');
      const norm = saved ? normalizeLoopbackWsUrl(saved) : null;
      if (norm) return norm;
    } catch (_) {}
    return DEFAULT_LOGGER_URL;
  });
  const [loggerMeta, setLoggerMeta] = useState(() => {
    let initialUrl = DEFAULT_LOGGER_URL;
    try {
      const saved = localStorage.getItem('tb-logger-url');
      const norm = saved ? normalizeLoopbackWsUrl(saved) : null;
      if (norm) initialUrl = norm;
    } catch (_) {}
    return {
      connected: false,
      connecting: false,
      rxCount: 0,
      error: null,
      url: initialUrl,
    };
  });

  const userDisconnectedRef = useRef(false);
  const loggerWsRef = useRef(null);
  const loggerConnGenRef = useRef(0);
  const loggerPostQueueRef = useRef(Promise.resolve());
  const loggerPendingCountRef = useRef(0);

  const historyRef = useRef(Object.fromEntries(WHEEL_CODES.map((c) => [c, []])));
  const [historyTick, setHistoryTick] = useState(0);
  const frozenRef = useRef(false);
  frozenRef.current = chartsFrozen;

  const serialSlotsRef = useRef(serialSlots);
  serialSlotsRef.current = serialSlots;

  const serialPortsRef = useRef({
    1: { port: null, reader: null, writer: null, reading: false },
    2: { port: null, reader: null, writer: null, reading: false },
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem('tb-theme', theme);
    } catch (_) {}
  }, [theme]);

  const toggleTheme = useCallback(() => {
    const root = document.documentElement;
    root.classList.add('theme-switching');
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
    void root.offsetHeight;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        root.classList.remove('theme-switching');
      });
    });
  }, []);

  const pushLocalLog = useCallback((tag, text) => {
    setLocalLogs((prev) => {
      const next = [...prev, { ts: new Date().toISOString(), tag, text: String(text).slice(0, 260) }];
      return next.slice(-60);
    });
  }, []);

  const postCommand = useCallback(async (payload) => {
    try {
      const resp = await fetch('/api/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const json = await resp.json().catch(() => null);
      if (!resp.ok) throw new Error(json?.error || `HTTP ${resp.status}`);
      if (json?.state) setState(json.state);
      return json;
    } catch (err) {
      pushLocalLog('ERR', `Помилка команди: ${err.message}`);
      return null;
    }
  }, [pushLocalLog]);

  const updateConfig = useCallback((configPatch) => {
    return postCommand({ action: 'config', config: configPatch });
  }, [postCommand]);

  const updateModuleSensor = useCallback((moduleKey, field, value) => {
    return postCommand({
      action: 'config',
      config: {
        moduleSensors: {
          [moduleKey]: { [field]: value },
        },
      },
    });
  }, [postCommand]);

  const writeSerialLine = useCallback(async (portIdx, line) => {
    const slot = serialPortsRef.current[portIdx];
    if (!slot || !slot.writer) return false;
    try {
      await slot.writer.write(new TextEncoder().encode(`${String(line).trim()}\n`));
      return true;
    } catch (err) {
      pushLocalLog(`USB${portIdx}`, `Помилка запису: ${err.message}`);
      return false;
    }
  }, [pushLocalLog]);

  const sendLoggerCommand = useCallback((line) => {
    const ws = loggerWsRef.current;
    const clean = String(line || '').trim();
    if (!ws || ws.readyState !== WebSocket.OPEN || !clean) return false;
    if (clean.length > 255) {
      pushLocalLog('LOGGER', `Команда задовга (${clean.length} > 255 символів) — не надіслано.`);
      return false;
    }
    if (/[^\x20-\x7E]/.test(clean)) {
      pushLocalLog('LOGGER', 'Команда містить недопустимі не-ASCII символи — не надіслано.');
      return false;
    }
    try {
      ws.send(clean);
      return true;
    } catch (err) {
      pushLocalLog('LOGGER', `Помилка відправки команди: ${err.message}`);
      return false;
    }
  }, [pushLocalLog]);

  const disconnectLogger = useCallback(async (silent = false) => {
    loggerConnGenRef.current += 1;
    const ws = loggerWsRef.current;
    loggerWsRef.current = null;
    if (ws) {
      try {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close(1000, 'user disconnect');
        }
      } catch (_) {}
    }
    setLoggerMeta((prev) => ({ ...prev, connected: false, connecting: false }));
    if (!silent) {
      pushLocalLog('LOGGER', 'Відключено від локального логера.');
    }
    // Wait for any already-dispatched telemetry POST before clearing server sourceMode
    try {
      await loggerPostQueueRef.current;
    } catch (_) {}
    await postCommand({ action: 'logger_disconnect' });
  }, [postCommand, pushLocalLog]);

  const connectLogger = useCallback((overrideUrl) => {
    const candidate = overrideUrl !== undefined ? overrideUrl : loggerUrl;
    const validUrl = normalizeLoopbackWsUrl(candidate);
    if (!validUrl) {
      const msg = 'Дозволено лише локальну адресу логера (ws://127.0.0.1:8765/ws або ws://localhost:8765/ws).';
      setLoggerMeta((prev) => ({ ...prev, error: msg }));
      pushLocalLog('LOGGER', msg);
      return false;
    }

    try {
      localStorage.setItem('tb-logger-url', validUrl);
    } catch (_) {}
    setLoggerUrl(validUrl);

    const hadActiveSocket = Boolean(loggerWsRef.current);
    loggerConnGenRef.current += 1;
    const myGen = loggerConnGenRef.current;

    if (loggerWsRef.current) {
      const prev = loggerWsRef.current;
      loggerWsRef.current = null;
      try {
        prev.onopen = null;
        prev.onmessage = null;
        prev.onerror = null;
        prev.onclose = null;
        prev.close(1000, 'reconnect');
      } catch (_) {}
    }

    setLoggerMeta({ connected: false, connecting: true, rxCount: 0, error: null, url: validUrl });
    pushLocalLog('LOGGER', `Підключення до ${validUrl}…`);

    let ws;
    try {
      ws = new WebSocket(validUrl);
    } catch (err) {
      const msg = `Не вдалося відкрити WebSocket: ${err.message}`;
      setLoggerMeta({ connected: false, connecting: false, rxCount: 0, error: msg, url: validUrl });
      pushLocalLog('LOGGER', msg);
      if (hadActiveSocket) {
        postCommand({ action: 'logger_disconnect' });
      }
      return false;
    }

    loggerWsRef.current = ws;
    let openedOnce = false;

    ws.onopen = () => {
      if (loggerConnGenRef.current !== myGen || loggerWsRef.current !== ws) return;
      openedOnce = true;
      setLoggerMeta({ connected: true, connecting: false, rxCount: 0, error: null, url: validUrl });
      pushLocalLog('LOGGER', `Підключено до локального логера (${validUrl}).`);
    };

    ws.onmessage = (evt) => {
      if (loggerConnGenRef.current !== myGen || loggerWsRef.current !== ws) return;
      const line = typeof evt.data === 'string' ? evt.data.trim() : '';
      if (!line) return;
      if (!line.startsWith('{') || !line.endsWith('}')) {
        pushLocalLog('LOGGER', line);
        return;
      }
      let json;
      try {
        json = JSON.parse(line);
      } catch (_) {
        pushLocalLog('LOGGER', line);
        return;
      }
      if (!json || typeof json !== 'object') return;
      if (json.type === 'techbit_time') {
        pushLocalLog('LOGGER', `Час блока виставлено: ${json.iso || json.utc}`);
      }
      setLoggerMeta((prev) => ({
        ...prev,
        connected: true,
        connecting: false,
        rxCount: prev.rxCount + 1,
      }));
      json._source = 'logger';

      // Keep POSTs strictly ordered and drop backlog if browser tab falls behind
      if (loggerPendingCountRef.current >= 16) return;
      loggerPendingCountRef.current += 1;
      loggerPostQueueRef.current = loggerPostQueueRef.current
        .then(async () => {
          try {
            if (loggerConnGenRef.current !== myGen || loggerWsRef.current !== ws) return;
            const resp = await fetch('/api/telemetry', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(json),
            });
            if (resp.ok && loggerConnGenRef.current === myGen && loggerWsRef.current === ws) {
              const ack = await resp.json();
              if (Array.isArray(ack.commands)) {
                for (const cmd of ack.commands) sendLoggerCommand(cmd);
              }
            }
          } catch (_) {
            // Workbench HTTP server briefly unavailable — ignore transient frame
          } finally {
            loggerPendingCountRef.current = Math.max(0, loggerPendingCountRef.current - 1);
          }
        });
    };

    ws.onerror = () => {
      if (loggerConnGenRef.current !== myGen || loggerWsRef.current !== ws) return;
      const msg = 'Логер не відповідає. Запусти record.bat / record.sh на цьому ПК.';
      setLoggerMeta((prev) => ({ ...prev, error: msg }));
    };

    ws.onclose = () => {
      if (loggerConnGenRef.current !== myGen || loggerWsRef.current !== ws) return;
      loggerConnGenRef.current += 1;
      loggerWsRef.current = null;
      const msg = openedOnce
        ? 'З’єднання з логером закрито.'
        : 'Логер не відповідає на ' + validUrl + ' — запусти record.bat / record.sh.';
      setLoggerMeta((prev) => ({
        ...prev,
        connected: false,
        connecting: false,
        error: openedOnce ? null : msg,
      }));
      pushLocalLog('LOGGER', msg);
      if (openedOnce || hadActiveSocket) {
        loggerPostQueueRef.current
          .catch(() => {})
          .finally(() => {
            postCommand({ action: 'logger_disconnect' });
          });
      }
    };

    return true;
  }, [loggerUrl, postCommand, pushLocalLog, sendLoggerCommand]);

  const toggleLogger = useCallback(() => {
    if (loggerWsRef.current && (loggerMeta.connected || loggerMeta.connecting)) {
      disconnectLogger();
    } else {
      connectLogger();
    }
  }, [connectLogger, disconnectLogger, loggerMeta.connected, loggerMeta.connecting]);

  useEffect(() => {
    const notifyBeacon = () => {
      if (!loggerWsRef.current) return;
      try {
        if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
          navigator.sendBeacon(
            '/api/command',
            new Blob([JSON.stringify({ action: 'logger_disconnect' })], { type: 'application/json' })
          );
        }
      } catch (_) {}
    };
    window.addEventListener('beforeunload', notifyBeacon);
    return () => {
      window.removeEventListener('beforeunload', notifyBeacon);
      loggerConnGenRef.current += 1;
      const ws = loggerWsRef.current;
      loggerWsRef.current = null;
      if (ws) {
        notifyBeacon();
        try {
          ws.onopen = null;
          ws.onmessage = null;
          ws.onerror = null;
          ws.onclose = null;
          ws.close(1000, 'unmount');
        } catch (_) {}
      }
    };
  }, []);

  const sendCliCommand = useCallback(async (cmd, target = 'all') => {
    const clean = String(cmd || '').trim();
    if (!clean) return;
    let sentUsb = 0;
    let sentLogger = false;
    if (target === '1' || target === 'all') {
      if (await writeSerialLine(1, clean)) sentUsb += 1;
    }
    if (target === '2' || target === 'all') {
      if (await writeSerialLine(2, clean)) sentUsb += 1;
    }
    if (target === 'logger' || target === 'all') {
      sentLogger = sendLoggerCommand(clean);
    }
    if (target === 'all') {
      if (sentUsb === 0 && !sentLogger) {
        await postCommand({ action: 'raw', cmd: clean });
      }
      pushLocalLog('CLI', `> ${clean}${sentLogger ? ' (через логер)' : ''}`);
    } else if (sentUsb > 0 || sentLogger) {
      pushLocalLog('CLI', `> ${clean}${sentLogger ? ' (через логер)' : ` (USB ${target})`}`);
    } else {
      const label = target === 'logger' ? 'Логер (127.0.0.1)' : `USB ${target}`;
      pushLocalLog('ERR', `${label} не підключено — команду «${clean}» не надіслано.`);
    }
  }, [postCommand, pushLocalLog, sendLoggerCommand, writeSerialLine]);

  const setLogMode = useCallback(async (mode) => {
    const allowed = ['features', 'features_fft', 'raw_adc'];
    if (!allowed.includes(mode)) return;
    const espCmd = mode === 'features' ? 'log features' : mode === 'raw_adc' ? 'log raw' : 'log fft';
    let sentUsb = 0;
    for (const portIdx of [1, 2]) {
      if (await writeSerialLine(portIdx, espCmd)) sentUsb += 1;
    }
    const sentLogger = sendLoggerCommand(espCmd);
    const directDelivered = sentUsb > 0 || sentLogger;
    await postCommand({ action: 'config', config: { logMode: mode }, skipQueue: directDelivered });
    if (sentUsb > 0) pushLocalLog('LOGMODE', `ESP32 USB (${sentUsb}) -> ${espCmd}`);
    if (sentLogger) pushLocalLog('LOGMODE', `Логер (127.0.0.1) -> ${espCmd}`);
  }, [postCommand, writeSerialLine, sendLoggerCommand, pushLocalLog]);

  const disconnectSerialPort = useCallback(async (portIdx) => {
    const slot = serialPortsRef.current[portIdx];
    slot.reading = false;
    try {
      if (slot.reader) {
        await slot.reader.cancel();
        slot.reader.releaseLock();
      }
    } catch (_) {}
    try {
      if (slot.writer) slot.writer.releaseLock();
    } catch (_) {}
    try {
      if (slot.port) await slot.port.close();
    } catch (_) {}
    slot.reader = null;
    slot.writer = null;
    slot.port = null;
    setSerialMeta((prev) => ({ ...prev, [portIdx]: { connected: false, rxCount: 0, label: 'USB' } }));
    pushLocalLog(`USB${portIdx}`, 'Порт відключено.');
  }, [pushLocalLog]);

  const disconnectAllSerial = useCallback(async () => {
    userDisconnectedRef.current = true;
    if (serialPortsRef.current[1].port) await disconnectSerialPort(1);
    if (serialPortsRef.current[2].port) await disconnectSerialPort(2);
  }, [disconnectSerialPort]);

  const openAndReadSerialPort = useCallback(async (portIdx, port, isAuto = false) => {
    const slot = serialPortsRef.current[portIdx];
    if (!port || (slot.port && slot.reading)) return;
    const otherIdx = portIdx === 1 ? 2 : 1;
    if (serialPortsRef.current[otherIdx].port === port) return;

    const label = getUsbPortLabel(port);
    try {
      if (!port.readable) {
        await port.open({ baudRate: 115200 });
      }
      slot.port = port;
      slot.reading = true;
      if (port.writable) slot.writer = port.writable.getWriter();
      setSerialMeta((prev) => ({ ...prev, [portIdx]: { connected: true, rxCount: 0, label } }));
      pushLocalLog(
        `USB${portIdx}`,
        `${isAuto ? 'Автопідключення' : 'Порт відкрито'}: ${label} (115200 baud).`
      );

      const decoder = new TextDecoder();
      const reader = port.readable.getReader();
      slot.reader = reader;
      let buffer = '';

      while (slot.reading) {
        const { value, done } = await reader.read();
        if (done) break;
        if (!value) continue;
        buffer += decoder.decode(value, { stream: true });
        let nlIdx;
        while ((nlIdx = buffer.indexOf('\n')) !== -1) {
          const line = buffer.slice(0, nlIdx).trim();
          buffer = buffer.slice(nlIdx + 1);
          if (!line) continue;
          if (!line.startsWith('{') || !line.endsWith('}')) {
            pushLocalLog(`USB${portIdx}`, line);
            continue;
          }
          try {
            const json = JSON.parse(line);
            setSerialMeta((prev) => ({
              ...prev,
              [portIdx]: { connected: true, rxCount: prev[portIdx].rxCount + 1, label },
            }));
            const slotOverride = serialSlotsRef.current[portIdx];
            json._source = 'serial';
            if (slotOverride && slotOverride !== 'auto') json._slotOverride = slotOverride;
            const resp = await fetch('/api/telemetry', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(json),
            });
            if (resp.ok) {
              const ack = await resp.json();
              if (Array.isArray(ack.commands)) {
                for (const cmd of ack.commands) await writeSerialLine(portIdx, cmd);
              }
            }
          } catch (_) {
            pushLocalLog(`USB${portIdx}`, line);
          }
        }
      }
    } catch (err) {
      if (err && err.name !== 'NotFoundError') {
        const msg =
          err.name === 'NetworkError' || /Failed to open/i.test(err.message || '')
            ? 'Порт зайнятий іншою програмою (закрийте Serial Monitor).'
            : `Помилка Serial: ${err.message}`;
        pushLocalLog(`USB${portIdx}`, msg);
      }
    } finally {
      if (slot.port) await disconnectSerialPort(portIdx);
    }
  }, [disconnectSerialPort, pushLocalLog, writeSerialLine]);

  const toggleSerialPort = useCallback(async (portIdx) => {
    if (typeof navigator === 'undefined' || !('serial' in navigator)) {
      pushLocalLog('USB', 'Web Serial працює у Chrome / Edge.');
      return;
    }
    const slot = serialPortsRef.current[portIdx];
    if (slot.port && slot.reading) {
      userDisconnectedRef.current = true;
      await disconnectSerialPort(portIdx);
      return;
    }

    try {
      userDisconnectedRef.current = false;
      const port = await navigator.serial.requestPort();
      await openAndReadSerialPort(portIdx, port, false);
    } catch (err) {
      if (err && err.name !== 'NotFoundError') {
        pushLocalLog(`USB${portIdx}`, `Помилка Serial: ${err.message}`);
      }
    }
  }, [disconnectSerialPort, openAndReadSerialPort, pushLocalLog]);

  // Auto-connect to previously authorized ESP32 COM ports on page load & USB hot-plug
  useEffect(() => {
    if (typeof navigator === 'undefined' || !('serial' in navigator)) return undefined;
    let cancelled = false;

    const tryAutoConnectExisting = async () => {
      try {
        const ports = await navigator.serial.getPorts();
        if (cancelled || userDisconnectedRef.current || ports.length === 0) return;
        for (const port of ports) {
          if (cancelled) break;
          if (!serialPortsRef.current[1].port) {
            openAndReadSerialPort(1, port, true);
          } else if (!serialPortsRef.current[2].port) {
            openAndReadSerialPort(2, port, true);
          }
        }
      } catch (_) {}
    };

    const handleConnect = (evt) => {
      const port = evt.target;
      if (!port) return;
      userDisconnectedRef.current = false;
      if (!serialPortsRef.current[1].port) {
        openAndReadSerialPort(1, port, true);
      } else if (!serialPortsRef.current[2].port) {
        openAndReadSerialPort(2, port, true);
      }
    };

    const handleDisconnect = (evt) => {
      const port = evt.target;
      if (!port) return;
      for (const idx of [1, 2]) {
        if (serialPortsRef.current[idx].port === port) {
          disconnectSerialPort(idx);
        }
      }
    };

    tryAutoConnectExisting();
    navigator.serial.addEventListener('connect', handleConnect);
    navigator.serial.addEventListener('disconnect', handleDisconnect);
    return () => {
      cancelled = true;
      navigator.serial.removeEventListener('connect', handleConnect);
      navigator.serial.removeEventListener('disconnect', handleDisconnect);
    };
  }, [openAndReadSerialPort, disconnectSerialPort]);

  const clearCharts = useCallback(() => {
    for (const code of WHEEL_CODES) historyRef.current[code] = [];
    setHistoryTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const es = new EventSource('/api/events');
    es.onopen = () => setSseConnected(true);
    es.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        setSseConnected(true);
        setState(data);
        if (!frozenRef.current && Array.isArray(data.axles)) {
          for (const ax of data.axles) {
            for (const side of [ax.left, ax.right]) {
              const arr = historyRef.current[side.code];
              if (!arr) continue;
              arr.push(side.online ? Number(side.rmsMmS || 0) : null);
              if (arr.length > 90) arr.shift();
            }
          }
          setHistoryTick((t) => t + 1);
        }
      } catch (_) {}
    };
    es.onerror = () => setSseConnected(false);
    return () => es.close();
  }, []);

  useEffect(() => {
    const profileId = state?.config?.rigProfile || 'mvp_front';
    const allowed = PROFILE_WHEEL_MAP[profileId] || WHEEL_CODES;
    if (!allowed.includes(selectedWheel)) {
      setSelectedWheel(allowed[0]);
    }
  }, [state?.config?.rigProfile, selectedWheel]);

  const serialSupported = typeof navigator !== 'undefined' && 'serial' in navigator;
  const anySerialConnected = Boolean(serialMeta[1].connected || serialMeta[2].connected);
  const hasLiveConnection = Boolean(
    anySerialConnected ||
    loggerMeta.connected ||
    (state?.source?.mode && state.source.mode !== 'waiting') ||
    (state?.indicator?.activeAxles || 0) > 0 ||
    state?.s3Master?.online
  );

  const value = useMemo(() => ({
    theme,
    toggleTheme,
    state,
    sseConnected,
    hasLiveConnection,
    anySerialConnected,
    selectedWheel,
    setSelectedWheel,
    chartsFrozen,
    setChartsFrozen,
    historyRef,
    historyTick,
    clearCharts,
    localLogs,
    pushLocalLog,
    simScenario,
    setSimScenario,
    serialSupported,
    serialSlots,
    setSerialSlots,
    serialMeta,
    toggleSerialPort,
    disconnectSerialPort,
    disconnectAllSerial,
    loggerUrl,
    setLoggerUrl,
    loggerMeta,
    connectLogger,
    disconnectLogger,
    toggleLogger,
    postCommand,
    updateConfig,
    updateModuleSensor,
    sendCliCommand,
    setLogMode,
  }), [
    theme,
    toggleTheme,
    state,
    sseConnected,
    hasLiveConnection,
    anySerialConnected,
    selectedWheel,
    chartsFrozen,
    historyTick,
    clearCharts,
    localLogs,
    pushLocalLog,
    simScenario,
    serialSupported,
    serialSlots,
    serialMeta,
    toggleSerialPort,
    disconnectSerialPort,
    disconnectAllSerial,
    loggerUrl,
    loggerMeta,
    connectLogger,
    disconnectLogger,
    toggleLogger,
    postCommand,
    updateConfig,
    updateModuleSensor,
    sendCliCommand,
    setLogMode,
  ]);

  return <WorkbenchContext.Provider value={value}>{children}</WorkbenchContext.Provider>;
}

export function useWorkbench() {
  const ctx = useContext(WorkbenchContext);
  if (!ctx) throw new Error('useWorkbench must be used inside WorkbenchProvider');
  return ctx;
}
