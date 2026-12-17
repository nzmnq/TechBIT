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
  wifi: 'Wi-Fi Push',
  ip_poll: 'IP Опитування',
  simulator: 'Симулятор',
};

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

  const userDisconnectedRef = useRef(false);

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
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const json = await resp.json();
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

  const sendCliCommand = useCallback(async (cmd, target = 'all') => {
    const clean = String(cmd || '').trim();
    if (!clean) return;
    let sentUsb = 0;
    if (target === '1' || target === 'all') {
      if (await writeSerialLine(1, clean)) sentUsb += 1;
    }
    if (target === '2' || target === 'all') {
      if (await writeSerialLine(2, clean)) sentUsb += 1;
    }
    if (target === 'all' || sentUsb === 0) {
      await postCommand({ action: 'raw', cmd: clean });
    }
    pushLocalLog('CLI', `> ${clean}`);
  }, [postCommand, pushLocalLog, writeSerialLine]);

  const setLogMode = useCallback(async (mode) => {
    const allowed = ['features', 'features_fft', 'raw_adc'];
    if (!allowed.includes(mode)) return;
    await updateConfig({ logMode: mode });
    const espCmd = mode === 'features' ? 'log features' : mode === 'raw_adc' ? 'log raw' : 'log fft';
    let sentUsb = 0;
    for (const portIdx of [1, 2]) {
      if (await writeSerialLine(portIdx, espCmd)) sentUsb += 1;
    }
    if (sentUsb > 0) pushLocalLog('LOGMODE', `ESP32 USB (${sentUsb}) -> ${espCmd}`);
  }, [updateConfig, writeSerialLine, pushLocalLog]);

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
