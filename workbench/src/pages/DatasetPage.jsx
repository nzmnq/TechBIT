import React, { useCallback, useEffect, useState } from 'react';
import {
  FAULT_OPTIONS,
  S3_LINK_OPTIONS,
  S3_MODE_OPTIONS,
  TEMP_OPTIONS,
  VIB_OPTIONS,
  fmtUaNum,
  fmtUtcTime,
  getFaultLabel,
  useWorkbench,
} from '../context/WorkbenchContext';
import {
  ActivityIcon,
  CheckIcon,
  CopyIcon,
  DownloadIcon,
  EditIcon,
  FlagIcon,
  IconSwap,
  PlayIcon,
  PlugIcon,
  RotateCcwIcon,
  StopIcon,
  TrashIcon,
  UndoIcon,
} from '../components/Icons';
import LiveCharts from '../components/LiveCharts';

const SPEEDS = [0, 40, 60, 80, 100];

const MARK_LABELS = {
  POTHOLE: 'Яма',
  BRAKE: 'Гальмування',
  TURN: 'Поворот',
  ANOMALY: 'Шум / Підозра',
  ROUGH_ROAD: 'Яма на ямі',
};

const LOG_MODES = [
  { id: 'features', label: 'Ознаки', hint: '~15 КБ/хв' },
  { id: 'features_fft', label: '+ FFT 32', hint: '~45 КБ/хв' },
  { id: 'raw_adc', label: 'RAW 9 кГц', hint: '~320 КБ/хв' },
];

function fmtDuration(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

function logModeShort(mode) {
  if (mode === 'raw_adc') return 'RAW 9 кГц';
  if (mode === 'features_fft') return '+ FFT 32';
  return 'Ознаки';
}

export default function DatasetPage() {
  const {
    state,
    simScenario,
    setSimScenario,
    serialSupported,
    serialSlots,
    setSerialSlots,
    serialMeta,
    toggleSerialPort,
    postCommand,
    updateConfig,
    updateModuleSensor,
    setLogMode,
  } = useWorkbench();

  const cfg = state?.config || {
    rigProfile: 'mvp_front',
    vehicleClass: 'crossover',
    baselineMinSamples: 25,
    logMode: 'features_fft',
    moduleSensors: {
      frontLeft: { vib: 'piezo_mcp6002', temp: 'sht40' },
      frontRight: { vib: 'piezo_mcp6002', temp: 'sht40' },
      s3Master: { mode: 's3_can_lte_led', link: 'can_500k' },
    },
  };
  const activeLogMode = cfg.logMode || 'features_fft';
  const source = state?.source || { mode: 'waiting', packetCount: 0, wifiUrls: [] };
  const simActive = source.mode === 'simulator';
  const pollActive = source.mode === 'ip_poll';
  const wifiUrl = source.wifiUrls?.[0] || 'http://localhost:5050/api/telemetry';

  const ds = state?.dataset || {
    active: false,
    logMode: activeLogMode,
    sessionId: null,
    elapsedSec: 0,
    sampleCount: 0,
    fftFrames: 0,
    rawFrames: 0,
    estimatedKb: 0,
    speedKmh: 60,
    potholeMarks: 0,
    eventCounts: {},
    marksLog: [],
    roughRoadMode: false,
    roughRoadFrames: 0,
    sessions: [],
  };

  const frontAxle = state?.axles?.[0];
  const left = frontAxle?.left;
  const right = frontAxle?.right;

  const [passport, setPassport] = useState({
    vehicle_model: 'Hyundai Santa Fe',
    wheel_diameter_inch: 18,
    condition: 'BEFORE_REPAIR',
    fault_label: 'HEALTHY_BASELINE',
    fault_wheel: 'NONE',
    paired_session_id: '',
    ambient_temp_c: 10,
    road_notes: 'Асфальт 40/60/80 км/год + тестові ями',
    mechanic_notes: '',
  });

  const [flashTag, setFlashTag] = useState(null);
  const [passportToast, setPassportToast] = useState('');
  const [sourceTab, setSourceTab] = useState('sim'); // 'sim' | 'usb' | 'wifi'
  const [ipInput, setIpInput] = useState('');
  const [copiedWifi, setCopiedWifi] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState(false);

  const [editingSessionId, setEditingSessionId] = useState(null);
  const [editDraft, setEditDraft] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);

  const syncActivePassport = useCallback(async (patch) => {
    if (!ds.active) return;
    const resp = await fetch('/api/dataset/passport', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    if (resp.ok) {
      setPassportToast('Оновлено в поточному записі');
      setTimeout(() => setPassportToast(''), 1800);
    }
  }, [ds.active]);

  const handleField = (key, val, autoSync = false) => {
    setPassport((prev) => ({ ...prev, [key]: val }));
    if (autoSync && ds.active) {
      syncActivePassport({ [key]: val });
    }
  };

  const startRecording = async () => {
    await fetch('/api/dataset/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...passport,
        vehicle_class: cfg.vehicleClass || 'crossover',
        log_mode: activeLogMode,
        speed_kmh: ds.speedKmh,
      }),
    });
  };

  const stopRecording = async () => {
    await fetch('/api/dataset/stop', { method: 'POST' });
  };

  const setSpeed = useCallback(async (speedKmh) => {
    await fetch('/api/dataset/mark', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ speedKmh }),
    });
  }, []);

  const markEvent = useCallback(async (eventTag) => {
    setFlashTag(eventTag);
    setTimeout(() => setFlashTag((cur) => (cur === eventTag ? null : cur)), 240);
    await fetch('/api/dataset/mark', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ eventTag }),
    });
  }, []);

  const toggleRoughRoadMode = useCallback(async () => {
    await fetch('/api/dataset/mark', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ roughRoadMode: !ds.roughRoadMode }),
    });
  }, [ds.roughRoadMode]);

  const undoLastMark = useCallback(async () => {
    await fetch('/api/dataset/undo-mark', { method: 'POST' });
  }, []);

  // Keyboard shortcuts while on Test page (ignored inside inputs/selects)
  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = e.target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;

      const key = e.key.toLowerCase();
      if (key === ' ' || key === 'p') {
        if (ds.active) {
          e.preventDefault();
          markEvent('POTHOLE');
        }
      } else if (key === 'r') {
        e.preventDefault();
        toggleRoughRoadMode();
      } else if (key === 'b' && ds.active) {
        e.preventDefault();
        markEvent('BRAKE');
      } else if (key === 't' && ds.active) {
        e.preventDefault();
        markEvent('TURN');
      } else if (key === 'a' && ds.active) {
        e.preventDefault();
        markEvent('ANOMALY');
      } else if (key === '0') {
        setSpeed(0);
      } else if (key === '4') {
        setSpeed(40);
      } else if (key === '6') {
        setSpeed(60);
      } else if (key === '8') {
        setSpeed(80);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [ds.active, markEvent, toggleRoughRoadMode, setSpeed]);

  const openSessionEdit = (session) => {
    setEditingSessionId(session.session_id);
    setConfirmDeleteId(null);
    setEditDraft({
      vehicle_model: session.vehicle_model || '',
      condition: session.condition || 'BEFORE_REPAIR',
      fault_label: session.fault_label || 'HEALTHY_BASELINE',
      fault_wheel: session.fault_wheel || 'NONE',
      paired_session_id: session.paired_session_id || '',
      mechanic_notes: session.mechanic_notes || '',
    });
  };

  const saveSessionEdit = async (e) => {
    e.preventDefault();
    if (!editingSessionId || !editDraft) return;
    const resp = await fetch(`/api/dataset/session/${encodeURIComponent(editingSessionId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(editDraft),
    });
    if (resp.ok) {
      setEditingSessionId(null);
      setEditDraft(null);
    }
  };

  const deleteSession = async (sessionId) => {
    const resp = await fetch(`/api/dataset/session/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    });
    if (resp.ok) {
      setConfirmDeleteId(null);
      if (editingSessionId === sessionId) setEditingSessionId(null);
    }
  };

  const handleCopy = async (text, setter) => {
    try {
      await navigator.clipboard.writeText(text);
      setter(true);
      setTimeout(() => setter(false), 1600);
    } catch (_) {}
  };

  const handleIpPoll = (e) => {
    e.preventDefault();
    if (pollActive) {
      postCommand({ action: 'ip_poll', url: null });
    } else if (ipInput.trim()) {
      postCommand({ action: 'ip_poll', url: ipInput.trim() });
    }
  };

  const handleScenarioChange = (next) => {
    setSimScenario(next);
    if (simActive) {
      postCommand({ action: 'simulator', enabled: true, scenario: next });
    }
  };

  const syncRightFromLeft = () => {
    updateConfig({
      moduleSensors: {
        frontRight: {
          vib: cfg.moduleSensors.frontLeft.vib,
          temp: cfg.moduleSensors.frontLeft.temp,
        },
      },
    });
  };

  const renderBaselineItem = (label, side) => {
    const b = side?.baseline || { samples: 0, meanRms: 0, stdRms: 0, lastZScore: 0, ready: false };
    const pct = Math.min(100, Math.round((b.samples / Math.max(1, cfg.baselineMinSamples || 25)) * 100));
    return (
      <div className="baseline-item">
        <div className="baseline-head">
          <strong className="small">
            <span className="mono">{side?.code || label}</span> · {label}
          </strong>
          <span className="tag" data-sev={b.ready ? 'ok' : 'info'}>
            {b.ready ? 'Норма готова' : `${pct}%`}
          </span>
        </div>
        <div className="progress-track" aria-hidden="true">
          <div className="progress-fill" data-ready={b.ready ? 'true' : 'false'} style={{ width: `${pct}%` }} />
        </div>
        <div className="baseline-nums">
          <div>
            <span>Норма RMS</span>
            <strong>{b.samples > 0 ? `${fmtUaNum(b.meanRms, 2)} ± ${fmtUaNum(b.stdRms, 2)}` : '—'}</strong>
          </div>
          <div>
            <span>Відхил. Z</span>
            <strong>{b.ready ? `${fmtUaNum(b.lastZScore, 1)} σ` : '—'}</strong>
          </div>
          <div>
            <span>Куртозис</span>
            <strong>{side?.online ? fmtUaNum(side.kurtosis, 1) : '—'}</strong>
          </div>
        </div>
      </div>
    );
  };

  const trainCmd = 'python ml_pipeline/train_evaluate.py datasets/';

  return (
    <div className="stack">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h1>Тест</h1>
          <p>
            Усе для тестових заїздів і збору даних під навчання: швидкі мітки ям, перемикання режимів запису, редагування сесій, симулятор і живий осцилограф.
          </p>
        </div>
        <div className="page-head-actions">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => postCommand({ action: 'relearn' })}
          >
            <RotateCcwIcon />
            <span>Перевчити норму</span>
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => postCommand({ action: 'reset' })}
          >
            Скинути тривоги
          </button>
        </div>
      </div>

      {/* ===== ПУЛЬТ ЗАЇЗДУ ТА МІТОК ===== */}
      <section className="panel test-cockpit" data-recording={ds.active ? 'true' : 'false'} aria-label="Пульт запису заїзду">
        <div className="cockpit-top">
          <div className="cockpit-status">
            <span className="rec-badge" data-active={ds.active ? 'true' : 'false'}>
              <span className="rec-dot" aria-hidden="true" />
              {ds.active ? (
                <>
                  ЗАПИС · {fmtDuration(ds.elapsedSec)} · {ds.sampleCount} кадр. · ~{ds.estimatedKb} КБ
                </>
              ) : (
                <>Готово до запису · {logModeShort(activeLogMode)}</>
              )}
            </span>
            {ds.active && ds.sessionId && (
              <span className="small muted mono">{ds.sessionId}</span>
            )}
            {passportToast && (
              <span className="tag" data-sev="ok">{passportToast}</span>
            )}
          </div>

          <div className="page-head-actions">
            <div className="seg" role="group" aria-label="Режим запису">
              {LOG_MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  title={m.hint}
                  aria-pressed={activeLogMode === m.id}
                  onClick={() => setLogMode(m.id)}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              className={`btn btn-lg ${ds.active ? 'btn-danger-solid' : 'btn-primary'}`}
              onClick={ds.active ? stopRecording : startRecording}
            >
              <IconSwap
                active={ds.active}
                inactiveIcon={<PlayIcon />}
                activeIcon={<StopIcon />}
              />
              <span>{ds.active ? 'Стоп і зберегти' : 'Старт запису'}</span>
            </button>
          </div>
        </div>

        {/* Швидкі параметри заїзду (можна міняти навіть під час запису) */}
        <div className="cockpit-quick-meta">
          <div className="field">
            <span>Етап</span>
            <div className="seg" role="group" aria-label="Етап ремонту">
              <button
                type="button"
                aria-pressed={passport.condition === 'BEFORE_REPAIR'}
                onClick={() => handleField('condition', 'BEFORE_REPAIR', true)}
              >
                ДО ремонту
              </button>
              <button
                type="button"
                aria-pressed={passport.condition === 'AFTER_REPAIR'}
                onClick={() => handleField('condition', 'AFTER_REPAIR', true)}
              >
                ПІСЛЯ ремонту
              </button>
            </div>
          </div>

          <label className="field">
            <span>Діагноз (мітка класу)</span>
            <select
              className="select select-sm"
              value={passport.fault_label}
              onChange={(e) => handleField('fault_label', e.target.value, true)}
            >
              {FAULT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <div className="field">
            <span>Проблемне колесо</span>
            <div className="seg" role="group" aria-label="Проблемне колесо">
              <button
                type="button"
                aria-pressed={passport.fault_wheel === 'NONE'}
                onClick={() => handleField('fault_wheel', 'NONE', true)}
              >
                Обидва ОК
              </button>
              <button
                type="button"
                className="mono"
                aria-pressed={passport.fault_wheel === 'AXLE1_LEFT'}
                onClick={() => handleField('fault_wheel', 'AXLE1_LEFT', true)}
              >
                T1-L
              </button>
              <button
                type="button"
                className="mono"
                aria-pressed={passport.fault_wheel === 'AXLE1_RIGHT'}
                onClick={() => handleField('fault_wheel', 'AXLE1_RIGHT', true)}
              >
                T1-R
              </button>
            </div>
          </div>

          <label className="field">
            <span>Авто</span>
            <input
              type="text"
              className="input input-sm"
              value={passport.vehicle_model}
              onChange={(e) => handleField('vehicle_model', e.target.value)}
              onBlur={() => syncActivePassport({ vehicle_model: passport.vehicle_model })}
            />
          </label>
        </div>

        {/* Швидкість та кнопки швидких міток */}
        <div className="cockpit-controls">
          <div className="speed-pad">
            <span className="speed-pad-label">Швидкість, км/год</span>
            <div className="speed-grid" role="group" aria-label="Швидкість руху">
              {SPEEDS.map((spd) => (
                <button
                  key={spd}
                  type="button"
                  className="speed-btn"
                  aria-pressed={ds.speedKmh === spd}
                  onClick={() => setSpeed(spd)}
                >
                  {spd === 0 ? 'Стоп' : spd}
                </button>
              ))}
            </div>
          </div>

          <div className="mark-pad">
            <span className="speed-pad-label">
              Позначки подій під час руху {!ds.active ? '· натисніть «Старт запису», щоб ставити разові мітки' : ''}
            </span>
            <div className="mark-grid">
              <button
                type="button"
                className="mark-btn"
                data-kind="pothole"
                data-flash={flashTag === 'POTHOLE' ? 'true' : 'false'}
                disabled={!ds.active}
                onClick={() => markEvent('POTHOLE')}
              >
                <span className="mark-btn-left">
                  <FlagIcon />
                  <span>Яма!</span>
                </span>
                <span className="mark-btn-meta">
                  <kbd>Space</kbd>
                  <span className="mark-count">{ds.potholeMarks || 0}</span>
                </span>
              </button>

              <button
                type="button"
                className="mark-btn"
                aria-pressed={Boolean(ds.roughRoadMode)}
                onClick={toggleRoughRoadMode}
                title="Перемикач дуже поганої дороги: безперервно позначає всі кадри як ROUGH_ROAD"
              >
                <span className="mark-btn-left">
                  <ActivityIcon />
                  <span>{ds.roughRoadMode ? 'Яма на ямі · ВКЛ' : 'Яма на ямі'}</span>
                </span>
                <span className="mark-btn-meta">
                  <kbd>R</kbd>
                  <span className="mark-count">{ds.roughRoadFrames || 0}</span>
                </span>
              </button>

              <button
                type="button"
                className="mark-btn"
                data-flash={flashTag === 'BRAKE' ? 'true' : 'false'}
                disabled={!ds.active}
                onClick={() => markEvent('BRAKE')}
              >
                <span className="mark-btn-left">
                  <span>Гальмування</span>
                </span>
                <span className="mark-btn-meta">
                  <kbd>B</kbd>
                  <span className="mark-count">{ds.eventCounts?.BRAKE || 0}</span>
                </span>
              </button>

              <button
                type="button"
                className="mark-btn"
                data-flash={flashTag === 'TURN' ? 'true' : 'false'}
                disabled={!ds.active}
                onClick={() => markEvent('TURN')}
              >
                <span className="mark-btn-left">
                  <span>Поворот</span>
                </span>
                <span className="mark-btn-meta">
                  <kbd>T</kbd>
                  <span className="mark-count">{ds.eventCounts?.TURN || 0}</span>
                </span>
              </button>

              <button
                type="button"
                className="mark-btn"
                data-flash={flashTag === 'ANOMALY' ? 'true' : 'false'}
                disabled={!ds.active}
                onClick={() => markEvent('ANOMALY')}
              >
                <span className="mark-btn-left">
                  <span>Шум / Підозра</span>
                </span>
                <span className="mark-btn-meta">
                  <kbd>A</kbd>
                  <span className="mark-count">{ds.eventCounts?.ANOMALY || 0}</span>
                </span>
              </button>
            </div>
          </div>
        </div>

        {/* Стрічка останніх міток + миттєве скасування */}
        <div className="marks-strip">
          <div className="marks-feed">
            <span className="muted">Останні мітки:</span>
            {(!ds.marksLog || ds.marksLog.length === 0) ? (
              <span className="muted">ще немає · клавіші 0 / 4 / 6 / 8 змінюють швидкість</span>
            ) : (
              ds.marksLog.slice(-6).reverse().map((m) => (
                <span key={m.id} className="mark-chip">
                  <strong>{MARK_LABELS[m.tag] || m.tag}</strong>
                  <span className="muted">{fmtUtcTime(m.ts_utc)}</span>
                  <span className="muted">{m.speed_kmh} км/год</span>
                </span>
              ))
            )}
          </div>
          {ds.marksLog && ds.marksLog.length > 0 && (
            <button type="button" className="btn btn-sm btn-quiet" onClick={undoLastMark}>
              <UndoIcon />
              <span>Скасувати останню</span>
            </button>
          )}
        </div>
      </section>

      {/* ===== ДВОКОЛОНКОВА РОБОЧА ЗОНА ТЕСТУ ===== */}
      <div className="test-grid">
        {/* ЛІВА КОЛОНКА: Осцилограф, Auto-Baseline, Додаткові поля паспорта */}
        <div className="stack">
          <LiveCharts />

          {/* Auto-Baseline */}
          <section className="panel" aria-labelledby="baseline-title">
            <div className="panel-head">
              <h2 id="baseline-title">Auto-Baseline (норма машини)</h2>
              <div className="seg" role="group" aria-label="Клас авто">
                <button
                  type="button"
                  aria-pressed={(cfg.vehicleClass || 'crossover') === 'crossover'}
                  onClick={() => updateConfig({ vehicleClass: 'crossover' })}
                >
                  Легковик
                </button>
                <button
                  type="button"
                  aria-pressed={cfg.vehicleClass === 'truck'}
                  onClick={() => updateConfig({ vehicleClass: 'truck' })}
                >
                  Фура 40 т
                </button>
              </div>
            </div>
            <div className="panel-body">
              <div className="baseline-grid">
                {renderBaselineItem('Ліве переднє', left)}
                {renderBaselineItem('Праве переднє', right)}
              </div>
            </div>
          </section>

          {/* Додаткові деталі паспорта заїзду */}
          <details className="disclosure">
            <summary>
              <span>Деталі паспорта заїзду (нотатки, парна сесія, температура)</span>
              <span className="small muted">{passport.mechanic_notes ? 'Є нотатки' : 'Опційно'}</span>
            </summary>
            <div className="disclosure-body stack-sm">
              <div className="form-grid">
                <label className="field">
                  <span>Діаметр диска</span>
                  <span className="input-unit">
                    <input
                      type="number"
                      className="input"
                      value={passport.wheel_diameter_inch}
                      onChange={(e) => handleField('wheel_diameter_inch', Number(e.target.value))}
                    />
                    <em>&quot;</em>
                  </span>
                </label>
                <label className="field">
                  <span>Темп. повітря</span>
                  <span className="input-unit">
                    <input
                      type="number"
                      className="input"
                      value={passport.ambient_temp_c}
                      onChange={(e) => handleField('ambient_temp_c', Number(e.target.value))}
                    />
                    <em>°C</em>
                  </span>
                </label>
                <label className="field">
                  <span>Парна сесія ID (ДО ↔ ПІСЛЯ)</span>
                  <input
                    type="text"
                    className="input mono"
                    placeholder="STO_2026_12_08_001"
                    value={passport.paired_session_id}
                    onChange={(e) => handleField('paired_session_id', e.target.value)}
                  />
                </label>
              </div>
              <div className="form-grid">
                <label className="field">
                  <span>Нотатки дороги</span>
                  <input
                    type="text"
                    className="input"
                    value={passport.road_notes}
                    onChange={(e) => handleField('road_notes', e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Нотатки механіка</span>
                  <input
                    type="text"
                    className="input"
                    placeholder="Напр. люфт правого підшипника, заміна FAG"
                    value={passport.mechanic_notes}
                    onChange={(e) => handleField('mechanic_notes', e.target.value)}
                  />
                </label>
              </div>
              {ds.active && (
                <div>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => syncActivePassport(passport)}
                  >
                    Зберегти паспорт у поточний запис
                  </button>
                </div>
              )}
            </div>
          </details>
        </div>

        {/* ПРАВА КОЛОНКА: Збережені сесії, Симулятор/USB/Wi-Fi, Датчики стенду */}
        <div className="stack">
          {/* Джерела сигналу та Симулятор */}
          <section className="panel" aria-labelledby="sources-title">
            <div className="panel-head">
              <h2 id="sources-title">Джерело сигналу</h2>
              <div className="seg" role="group" aria-label="Тип джерела">
                <button type="button" aria-pressed={sourceTab === 'sim'} onClick={() => setSourceTab('sim')}>
                  Симулятор
                </button>
                <button type="button" aria-pressed={sourceTab === 'usb'} onClick={() => setSourceTab('usb')}>
                  USB (2)
                </button>
                <button type="button" aria-pressed={sourceTab === 'wifi'} onClick={() => setSourceTab('wifi')}>
                  Wi-Fi / IP
                </button>
              </div>
            </div>

            <div className="panel-body stack-sm">
              {sourceTab === 'sim' && (
                <>
                  <div className="field">
                    <span>Кількість коліс стенду</span>
                    <div className="seg" role="group" aria-label="Профіль коліс">
                      <button
                        type="button"
                        aria-pressed={cfg.rigProfile === 'mvp_front'}
                        onClick={() => updateConfig({ rigProfile: 'mvp_front' })}
                      >
                        MVP: 2 колеса
                      </button>
                      <button
                        type="button"
                        aria-pressed={cfg.rigProfile === 'tractor_4'}
                        onClick={() => updateConfig({ rigProfile: 'tractor_4' })}
                      >
                        Тягач: 4
                      </button>
                      <button
                        type="button"
                        aria-pressed={cfg.rigProfile === 'full_10'}
                        onClick={() => updateConfig({ rigProfile: 'full_10' })}
                      >
                        Фура: 10
                      </button>
                    </div>
                  </div>

                  <div className="field">
                    <span>Сценарій перевірки</span>
                    <div className="inline-row">
                      <select
                        className="select"
                        aria-label="Сценарій симулятора"
                        value={simScenario}
                        onChange={(e) => handleScenarioChange(e.target.value)}
                      >
                        <option value="smooth">1. Рівна дорога (норма)</option>
                        <option value="cobblestone">2. Бруківка (фільтр)</option>
                        <option value="pothole_clip">3. Удар у яму (кліпінг)</option>
                        <option value="brake_drag">4. Перегрів гальма (Червоний)</option>
                        <option value="bearing_wear">5. Знос підшипника (1480 Гц)</option>
                        <option value="shadow_early">6. Ранній дрейф (тіньовий)</option>
                        <option value="link_loss">7. Обрив зв&apos;язку</option>
                        <option value="sensor_fault">8. Збій Vref / SHT40</option>
                      </select>
                      <button
                        type="button"
                        className={`btn ${simActive ? 'btn-danger' : 'btn-primary'}`}
                        onClick={() =>
                          postCommand({ action: 'simulator', enabled: !simActive, scenario: simScenario })
                        }
                      >
                        <IconSwap
                          active={simActive}
                          inactiveIcon={<PlayIcon />}
                          activeIcon={<StopIcon />}
                        />
                        <span>{simActive ? 'Стоп' : 'Старт'}</span>
                      </button>
                    </div>
                  </div>
                </>
              )}

              {sourceTab === 'usb' && (
                <div className="port-list">
                  {[1, 2].map((portIdx) => (
                    <div key={portIdx} className="port-item">
                      <button
                        type="button"
                        className={`btn btn-sm ${serialMeta[portIdx].connected ? '' : 'btn-primary'}`}
                        disabled={!serialSupported}
                        onClick={() => toggleSerialPort(portIdx)}
                      >
                        <PlugIcon />
                        <span>{serialMeta[portIdx].connected ? `Відкл. USB ${portIdx}` : `USB ${portIdx}`}</span>
                      </button>

                      <select
                        className="select select-sm"
                        aria-label={`Слот для USB ${portIdx}`}
                        value={serialSlots[portIdx]}
                        onChange={(e) =>
                          setSerialSlots((prev) => ({ ...prev, [portIdx]: e.target.value }))
                        }
                      >
                        <option value="auto">Авто (з JSON)</option>
                        <option value="T1-L">T1-L · Ліве пер.</option>
                        <option value="T1-R">T1-R · Праве пер.</option>
                        <option value="1">T1 · Вся вісь</option>
                        <option value="s3">S3 · Головний блок</option>
                        <option value="2">T2 · Тягач зад.</option>
                        <option value="3">P1 · Причіп 1</option>
                        <option value="4">P2 · Причіп 2</option>
                        <option value="5">P3 · Причіп 3</option>
                      </select>

                      <span className="small muted num">
                        {serialMeta[portIdx].connected ? `${serialMeta[portIdx].rxCount} pkt` : 'вільний'}
                      </span>
                    </div>
                  ))}
                  {!serialSupported && (
                    <p className="small muted">Для Web Serial відкрийте сторінку в Chrome або Edge.</p>
                  )}
                </div>
              )}

              {sourceTab === 'wifi' && (
                <div className="stack-sm">
                  <div className="field">
                    <span>Wi-Fi HTTP Push (POST JSON)</span>
                    <div className="inline-row">
                      <code className="endpoint-code" title={wifiUrl}>{wifiUrl}</code>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => handleCopy(wifiUrl, setCopiedWifi)}
                      >
                        <IconSwap
                          active={copiedWifi}
                          inactiveIcon={<CopyIcon />}
                          activeIcon={<CheckIcon />}
                        />
                        <span>{copiedWifi ? 'Є' : 'Копія'}</span>
                      </button>
                    </div>
                    {!source.wifiUrls?.length && (
                      <p className="small muted">
                        Зараз стенд приймає дані лише з цього комп&apos;ютера. Щоб плата надсилала їх по Wi-Fi,
                        запустіть стенд зі змінною WORKBENCH_HOST=0.0.0.0.
                      </p>
                    )}
                  </div>

                  <form className="field" onSubmit={handleIpPoll}>
                    <span>Опитування плати по IP</span>
                    <div className="inline-row">
                      <input
                        type="text"
                        className="input input-sm"
                        placeholder="192.168.1.50"
                        value={ipInput}
                        onChange={(e) => setIpInput(e.target.value)}
                      />
                      <button type="submit" className="btn btn-sm">
                        {pollActive ? 'Стоп' : 'Старт'}
                      </button>
                    </div>
                  </form>
                </div>
              )}
            </div>
          </section>

          {/* Збережені сесії датасету */}
          <section className="panel" aria-labelledby="sessions-title">
            <div className="panel-head">
              <h2 id="sessions-title">Збережені сесії ({ds.sessions.length})</h2>
              <span className="small muted mono">datasets/</span>
            </div>

            <div className="panel-body stack-sm">
              {ds.sessions.length === 0 ? (
                <div className="empty" style={{ padding: '24px 12px' }}>
                  <b>Записів ще немає</b>
                  <p>Оберіть етап, діагноз та натисніть «Старт запису» вгорі. Готові файли автоматично зберігаються у CSV і JSON.</p>
                </div>
              ) : (
                <div className="session-list">
                  {ds.sessions.map((s) => {
                    const isEditing = editingSessionId === s.session_id;
                    const isDeleting = confirmDeleteId === s.session_id;
                    return (
                      <article key={s.session_id} className="session-card">
                        <div className="session-top">
                          <strong className="mono small">{s.session_id}</strong>
                          <div className="session-tags">
                            <span
                              className="tag"
                              data-sev={s.condition === 'BEFORE_REPAIR' ? 'warn' : 'ok'}
                            >
                              {s.condition === 'BEFORE_REPAIR' ? 'ДО' : 'ПІСЛЯ'}
                            </span>
                            <span className="tag" data-sev="info">
                              {logModeShort(s.has_raw ? 'raw_adc' : s.log_mode)}
                            </span>
                          </div>
                        </div>

                        <div className="session-meta">
                          <strong>{getFaultLabel(s.fault_label)}</strong> · {s.vehicle_model}
                          {s.fault_wheel && s.fault_wheel !== 'NONE'
                            ? ` · ${s.fault_wheel === 'AXLE1_LEFT' ? 'T1-L' : s.fault_wheel === 'AXLE1_RIGHT' ? 'T1-R' : s.fault_wheel}`
                            : ''}
                        </div>

                        <div className="session-meta">
                          {s.sample_count} кадр. · ям: {s.pothole_marks}
                          {s.rough_road_frames > 0 ? ` · погана дорога: ${s.rough_road_frames}` : ''} ·{' '}
                          {fmtUtcTime(s.started_at_utc)} UTC
                        </div>

                        {s.mechanic_notes && (
                          <div className="small muted">{s.mechanic_notes}</div>
                        )}

                        {s.not_on_disk && (
                          <span className="tag" data-sev="crit" role="alert">
                            Не записано на диск: завантажте файли зараз
                          </span>
                        )}

                        <div className="session-actions">
                          <a
                            className="btn btn-sm btn-primary"
                            href={`/api/dataset/export/${encodeURIComponent(s.session_id)}?format=csv`}
                            download={`${s.session_id}.csv`}
                          >
                            <DownloadIcon />
                            <span>CSV</span>
                          </a>
                          <a
                            className="btn btn-sm"
                            href={`/api/dataset/export/${encodeURIComponent(s.session_id)}?format=json`}
                            download={`${s.session_id}.json`}
                          >
                            JSON
                          </a>
                          {s.has_raw && (
                            <a
                              className="btn btn-sm"
                              href={`/api/dataset/export/${encodeURIComponent(s.session_id)}?format=raw`}
                              download={`${s.session_id}_raw_9khz.csv`}
                            >
                              RAW
                            </a>
                          )}
                          <button
                            type="button"
                            className="btn btn-sm btn-quiet"
                            onClick={() => (isEditing ? setEditingSessionId(null) : openSessionEdit(s))}
                          >
                            <EditIcon />
                            <span>{isEditing ? 'Закрити' : 'Змінити'}</span>
                          </button>

                          {!isDeleting ? (
                            <button
                              type="button"
                              className="btn btn-sm btn-quiet btn-icon"
                              aria-label={`Видалити сесію ${s.session_id}`}
                              onClick={() => setConfirmDeleteId(s.session_id)}
                            >
                              <TrashIcon />
                            </button>
                          ) : (
                            <>
                              <button
                                type="button"
                                className="btn btn-sm btn-danger"
                                onClick={() => deleteSession(s.session_id)}
                              >
                                Видалити
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-quiet"
                                onClick={() => setConfirmDeleteId(null)}
                              >
                                Ні
                              </button>
                            </>
                          )}
                        </div>

                        {isEditing && editDraft && (
                          <form className="session-edit" onSubmit={saveSessionEdit}>
                            <div className="form-grid">
                              <label className="field">
                                <span>Етап</span>
                                <select
                                  className="select select-sm"
                                  value={editDraft.condition}
                                  onChange={(e) =>
                                    setEditDraft((prev) => ({ ...prev, condition: e.target.value }))
                                  }
                                >
                                  <option value="BEFORE_REPAIR">ДО ремонту</option>
                                  <option value="AFTER_REPAIR">ПІСЛЯ ремонту</option>
                                </select>
                              </label>

                              <label className="field">
                                <span>Діагноз</span>
                                <select
                                  className="select select-sm"
                                  value={editDraft.fault_label}
                                  onChange={(e) =>
                                    setEditDraft((prev) => ({ ...prev, fault_label: e.target.value }))
                                  }
                                >
                                  {FAULT_OPTIONS.map((opt) => (
                                    <option key={opt.value} value={opt.value}>
                                      {opt.label}
                                    </option>
                                  ))}
                                </select>
                              </label>

                              <label className="field">
                                <span>Колесо</span>
                                <select
                                  className="select select-sm"
                                  value={editDraft.fault_wheel}
                                  onChange={(e) =>
                                    setEditDraft((prev) => ({ ...prev, fault_wheel: e.target.value }))
                                  }
                                >
                                  <option value="NONE">Обидва ОК</option>
                                  <option value="AXLE1_LEFT">T1-L</option>
                                  <option value="AXLE1_RIGHT">T1-R</option>
                                </select>
                              </label>

                              <label className="field">
                                <span>Авто</span>
                                <input
                                  type="text"
                                  className="input input-sm"
                                  value={editDraft.vehicle_model}
                                  onChange={(e) =>
                                    setEditDraft((prev) => ({ ...prev, vehicle_model: e.target.value }))
                                  }
                                />
                              </label>
                            </div>

                            <label className="field">
                              <span>Нотатки механіка</span>
                              <input
                                type="text"
                                className="input input-sm"
                                value={editDraft.mechanic_notes}
                                onChange={(e) =>
                                  setEditDraft((prev) => ({ ...prev, mechanic_notes: e.target.value }))
                                }
                              />
                            </label>

                            <div className="inline-row">
                              <button type="submit" className="btn btn-sm btn-primary">
                                Зберегти зміни
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-quiet"
                                onClick={() => setEditingSessionId(null)}
                              >
                                Скасувати
                              </button>
                            </div>
                          </form>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}

              <div className="cmd-box">
                <code>{trainCmd}</code>
                <button
                  type="button"
                  className="btn btn-sm btn-quiet"
                  onClick={() => handleCopy(trainCmd, setCopiedCmd)}
                >
                  <IconSwap
                    active={copiedCmd}
                    inactiveIcon={<CopyIcon />}
                    activeIcon={<CheckIcon />}
                  />
                  <span>{copiedCmd ? 'Є' : 'Копія'}</span>
                </button>
              </div>
            </div>
          </section>

          {/* Макет датчиків (згорнуто за замовчуванням, щоб не заважало) */}
          <details className="disclosure">
            <summary>
              <span>Типи датчиків стенду (T1-L, T1-R, S3)</span>
              <span className="small muted">Для заміни на макеті</span>
            </summary>
            <div className="disclosure-body stack-sm">
              <div className="form-grid">
                <label className="field">
                  <span>T1-L · Вібрація</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.frontLeft.vib}
                    onChange={(e) => updateModuleSensor('frontLeft', 'vib', e.target.value)}
                  >
                    {VIB_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>T1-L · Температура</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.frontLeft.temp}
                    onChange={(e) => updateModuleSensor('frontLeft', 'temp', e.target.value)}
                  >
                    {TEMP_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>T1-R · Вібрація</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.frontRight.vib}
                    onChange={(e) => updateModuleSensor('frontRight', 'vib', e.target.value)}
                  >
                    {VIB_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>T1-R · Температура</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.frontRight.temp}
                    onChange={(e) => updateModuleSensor('frontRight', 'temp', e.target.value)}
                  >
                    {TEMP_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>S3 · Режим</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.s3Master.mode}
                    onChange={(e) => updateModuleSensor('s3Master', 'mode', e.target.value)}
                  >
                    {S3_MODE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>S3 · Шина</span>
                  <select
                    className="select select-sm"
                    value={cfg.moduleSensors.s3Master.link}
                    onChange={(e) => updateModuleSensor('s3Master', 'link', e.target.value)}
                  >
                    {S3_LINK_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </label>
              </div>
              <div>
                <button type="button" className="btn btn-sm" onClick={syncRightFromLeft}>
                  Скопіювати T1-L → T1-R
                </button>
              </div>
            </div>
          </details>
        </div>
      </div>
    </div>
  );
}
