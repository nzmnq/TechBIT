import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  fmtUaNum,
  fmtUtcTime,
  getS3LinkShort,
  getS3ModeShort,
  getTempShort,
  getVibShort,
  useWorkbench,
} from '../context/WorkbenchContext';
import { AlertIcon, WheelLogoIcon } from '../components/Icons';

const DEFAULT_THRESHOLDS = {
  tempWarnC: 70,
  tempCritC: 95,
  axleTempDeltaWarnC: 18,
  axleTempDeltaCritC: 35,
  vibWarnRmsMmS: 3.5,
  vibCritRmsMmS: 6.5,
  vibDeltaRatioWarn: 2.2,
  kurtosisWarn: 5.5,
  hfEnergyWarn: 0.56,
  zScoreWarn: 3.5,
  zScoreCrit: 6,
  yellowConfirmSec: 60,
  redConfirmSec: 5,
  autoBaselineEnabled: true,
  shadowModeEnabled: true,
};

const THRESHOLD_KEYS = Object.keys(DEFAULT_THRESHOLDS);

function slotLabel(slot) {
  const map = {
    1: '1 · тягач, передня',
    2: '2 · тягач, задня',
    3: '3 · причіп',
    4: '4 · причіп',
    5: '5 · причіп',
  };
  return map[slot] || `Вісь ${slot}`;
}

function buildWheelPinRows(code, sensorCfg) {
  const isRight = code.endsWith('-R');
  const piezoPin = isRight ? 'GPIO3 (ADC1_CH3)' : 'GPIO2 (ADC1_CH2)';
  const ntcPin = isRight ? 'GPIO4 (ADC1_CH4)' : 'GPIO0 (ADC1_CH0)';

  const rows = [];
  if (sensorCfg.vib === 'piezo_mcp6002') {
    rows.push(["Вібрація (П'єзо AFE)", piezoPin, 'MCP6002 Vref ≈ 1,65 В + BAT54S · DMA 9 кГц']);
  } else if (sensorCfg.vib === 'piezo_direct') {
    rows.push(["Вібрація (Прямий п'єзо)", piezoPin, 'Прямий ADC без зміщення Vref']);
  } else {
    rows.push(['Вібрація (MEMS / IMU)', 'GPIO6 / GPIO7', 'Цифровий акселерометр → RMS мм/с']);
  }

  if (sensorCfg.temp === 'sht40') {
    rows.push(['Темп. + Вологість (GY-SHT40)', 'GPIO8 / GPIO9', 'I2C 0x44/0x45 · контроль RH ≥ 85%']);
  } else if (sensorCfg.temp === 'ntc') {
    rows.push(['Температура (NTC 10k)', ntcPin, 'Аналоговий подільник · ENABLE_SHT40=0']);
  } else {
    rows.push(['GY-SHT40 (Основний)', 'GPIO8 / GPIO9', 'I2C °C + RH%']);
    rows.push(['NTC 10k (Резерв)', ntcPin, 'Аварійний канал при обриві I2C']);
  }

  rows.push(['Шина CAN (SN65HVD230)', 'GPIO21 (TX) / GPIO20 (RX)', '500 kbps · термінатор 120 Ом']);
  return rows;
}

export default function CliPage() {
  const {
    state,
    hasLiveConnection,
    localLogs,
    loggerUrl,
    loggerMeta,
    connectLogger,
    disconnectLogger,
    postCommand,
    updateConfig,
    sendCliCommand,
    setLogMode,
  } = useWorkbench();

  const cfg = state?.config;
  const s3 = state?.s3Master || { bleActive: false, sdMounted: false };
  const profile = state?.profile || { id: 'mvp_front', slots: [1], hasBridge: false, label: 'MVP Стенд' };
  const axles = state?.axles || [];
  const ms = cfg?.moduleSensors || {
    frontLeft: { vib: 'piezo_mcp6002', temp: 'sht40' },
    frontRight: { vib: 'piezo_mcp6002', temp: 'sht40' },
    s3Master: { mode: 's3_can_lte_led', link: 'can_500k' },
  };

  // Vehicle form state
  const [vehicleClass, setVehicleClass] = useState('crossover');
  const [rigProfile, setRigProfile] = useState('mvp_front');
  const [tractorId, setTractorId] = useState('SANTA_FE_MVP');
  const [trailerId, setTrailerId] = useState('TL_042');
  const [vehicleSavedNote, setVehicleSavedNote] = useState('');
  const syncedVehicleRef = useRef('');

  useEffect(() => {
    if (!state) return;
    const sig = `${state.config?.vehicleClass}|${state.config?.rigProfile}|${state.tractorId}|${state.trailerId}`;
    if (syncedVehicleRef.current === sig) return;
    syncedVehicleRef.current = sig;
    setVehicleClass(state.config?.vehicleClass || 'crossover');
    setRigProfile(state.config?.rigProfile || 'mvp_front');
    setTractorId(state.tractorId || 'SANTA_FE_MVP');
    setTrailerId(state.trailerId || 'TL_042');
  }, [state]);

  // Thresholds form state with dirty tracking
  const [formState, setFormState] = useState({ ...DEFAULT_THRESHOLDS });
  const syncedVersionRef = useRef(-1);

  const serverThresholds = useMemo(() => {
    if (!cfg) return DEFAULT_THRESHOLDS;
    return {
      tempWarnC: Number(cfg.tempWarnC ?? DEFAULT_THRESHOLDS.tempWarnC),
      tempCritC: Number(cfg.tempCritC ?? DEFAULT_THRESHOLDS.tempCritC),
      axleTempDeltaWarnC: Number(cfg.axleTempDeltaWarnC ?? DEFAULT_THRESHOLDS.axleTempDeltaWarnC),
      axleTempDeltaCritC: Number(cfg.axleTempDeltaCritC ?? DEFAULT_THRESHOLDS.axleTempDeltaCritC),
      vibWarnRmsMmS: Number(cfg.vibWarnRmsMmS ?? DEFAULT_THRESHOLDS.vibWarnRmsMmS),
      vibCritRmsMmS: Number(cfg.vibCritRmsMmS ?? DEFAULT_THRESHOLDS.vibCritRmsMmS),
      vibDeltaRatioWarn: Number(cfg.vibDeltaRatioWarn ?? DEFAULT_THRESHOLDS.vibDeltaRatioWarn),
      kurtosisWarn: Number(cfg.kurtosisWarn ?? DEFAULT_THRESHOLDS.kurtosisWarn),
      hfEnergyWarn: Number(cfg.hfEnergyWarn ?? DEFAULT_THRESHOLDS.hfEnergyWarn),
      zScoreWarn: Number(cfg.zScoreWarn ?? DEFAULT_THRESHOLDS.zScoreWarn),
      zScoreCrit: Number(cfg.zScoreCrit ?? DEFAULT_THRESHOLDS.zScoreCrit),
      yellowConfirmSec: Number(cfg.yellowConfirmSec ?? DEFAULT_THRESHOLDS.yellowConfirmSec),
      redConfirmSec: Number(cfg.redConfirmSec ?? DEFAULT_THRESHOLDS.redConfirmSec),
      autoBaselineEnabled: Boolean(cfg.autoBaselineEnabled ?? true),
      shadowModeEnabled: Boolean(cfg.shadowModeEnabled ?? true),
    };
  }, [cfg]);

  useEffect(() => {
    if (!cfg || syncedVersionRef.current === cfg.configVersion) return;
    syncedVersionRef.current = cfg.configVersion;
    setFormState(serverThresholds);
  }, [cfg, serverThresholds]);

  const changedKeys = useMemo(() => {
    const out = {};
    for (const k of THRESHOLD_KEYS) {
      if (typeof serverThresholds[k] === 'boolean') {
        if (Boolean(formState[k]) !== serverThresholds[k]) out[k] = true;
      } else if (Number(formState[k]) !== Number(serverThresholds[k])) {
        out[k] = true;
      }
    }
    return out;
  }, [formState, serverThresholds]);

  const changedCount = Object.keys(changedKeys).length;

  // Node mapping inline editor
  const [editingNodeId, setEditingNodeId] = useState(null);
  const [nodeSlotDraft, setNodeSlotDraft] = useState('1');
  const [nodeSideDraft, setNodeSideDraft] = useState('');

  // Console state
  const [cliTarget, setCliTarget] = useState('all');
  const [loggerUrlDraft, setLoggerUrlDraft] = useState(loggerUrl || 'ws://127.0.0.1:8765/ws');
  const [rawInput, setRawInput] = useState('');

  useEffect(() => {
    if (loggerUrl) setLoggerUrlDraft(loggerUrl);
  }, [loggerUrl]);
  const [cmdHistory, setCmdHistory] = useState([]);
  const [histCursor, setHistCursor] = useState(-1);
  const consoleRef = useRef(null);

  const mergedLogs = useMemo(() => {
    return [...(state?.logs || []), ...localLogs]
      .sort((a, b) => String(a.ts).localeCompare(String(b.ts)))
      .slice(-80);
  }, [state?.logs, localLogs]);

  useEffect(() => {
    const el = consoleRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    if (nearBottom) el.scrollTop = el.scrollHeight;
  }, [mergedLogs]);

  const handleVehicleSubmit = async (e) => {
    e.preventDefault();
    await updateConfig({
      vehicleClass,
      rigProfile,
      tractorId: tractorId.trim() || undefined,
      trailerId: trailerId.trim() || undefined,
    });
    setVehicleSavedNote('Записано');
    setTimeout(() => setVehicleSavedNote(''), 1800);
  };

  const handleField = (name, value) => {
    setFormState((prev) => ({ ...prev, [name]: value }));
  };

  const handleResetThresholds = () => {
    setFormState(serverThresholds);
  };

  const handleApplyThresholds = async (e) => {
    e.preventDefault();
    await updateConfig(formState);
  };

  const handlePushToS3 = async () => {
    await updateConfig(formState);
    // Split into 2 compact cfg commands (each < 160 bytes) so every line stays strictly under
    // firmware g_cmdBuf[256] (255 bytes + NUL) and drive_logger live_server MAX_CMD_LEN (255).
    const part1 = {
      temp_warn_c: Number(formState.tempWarnC),
      temp_crit_c: Number(formState.tempCritC),
      axle_temp_delta_warn_c: Number(formState.axleTempDeltaWarnC),
      axle_temp_delta_crit_c: Number(formState.axleTempDeltaCritC),
      vib_warn_rms: Number(formState.vibWarnRmsMmS),
      vib_warn_ratio: Number(formState.vibDeltaRatioWarn),
    };
    const part2 = {
      kurtosis_warn: Number(formState.kurtosisWarn),
      hf_energy_warn: Number(formState.hfEnergyWarn),
      z_score_warn: Number(formState.zScoreWarn),
      auto_baseline_enabled: Boolean(formState.autoBaselineEnabled),
      yellow_confirm_sec: Number(formState.yellowConfirmSec),
      shadow_mode_enabled: Boolean(formState.shadowModeEnabled),
    };
    await sendCliCommand(`cfg ${JSON.stringify(part1)}`, cliTarget);
    await sendCliCommand(`cfg ${JSON.stringify(part2)}`, cliTarget);
  };

  const handleAssignNode = async (nodeId) => {
    await postCommand({
      action: 'assign_node',
      nodeId,
      slot: Number(nodeSlotDraft),
      side: nodeSideDraft || undefined,
    });
    setEditingNodeId(null);
  };

  const handleRawSubmit = (e) => {
    e.preventDefault();
    const cmd = rawInput.trim();
    if (!cmd) return;
    sendCliCommand(cmd, cliTarget);
    setCmdHistory((prev) => [cmd, ...prev].slice(0, 30));
    setHistCursor(-1);
    setRawInput('');
  };

  const handleRawKeyDown = (e) => {
    if (e.key === 'ArrowUp' && cmdHistory.length > 0) {
      e.preventDefault();
      const next = Math.min(cmdHistory.length - 1, histCursor + 1);
      setHistCursor(next);
      setRawInput(cmdHistory[next]);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (histCursor <= 0) {
        setHistCursor(-1);
        setRawInput('');
      } else {
        const next = histCursor - 1;
        setHistCursor(next);
        setRawInput(cmdHistory[next]);
      }
    }
  };

  const isTruck = vehicleClass === 'truck';
  const showTrailer = rigProfile === 'full_10' || profile.hasBridge;
  const visibleNodes = axles.filter((ax) => ax.nodeId || profile.slots.includes(ax.slot));
  const activeLogMode = cfg?.logMode || 'features_fft';

  const fieldMeta = (key, defaultVal, digits = 0) => {
    const isChanged = Boolean(changedKeys[key]);
    if (isChanged) {
      return `Було ${digits > 0 ? fmtUaNum(serverThresholds[key], digits) : serverThresholds[key]}, ще не записано`;
    }
    if (defaultVal !== undefined) {
      return `За замовчуванням ${digits > 0 ? fmtUaNum(defaultVal, digits) : defaultVal}`;
    }
    return null;
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Налаштування</h1>
          <p>Зміни застосовуються в панелі та надсилаються в головний блок для збереження в пам&apos;яті.</p>
        </div>
      </div>

      {!hasLiveConnection && (
        <p className="notice" role="note" style={{ marginBottom: 24 }}>
          <AlertIcon />
          <span>Блок не підключено. Значення нижче локальні — надіслати їх у плату можна після підключення порту.</span>
        </p>
      )}

      <div className="settings">
        <nav className="toc" aria-label="Розділи налаштувань">
          <a href="#vehicle">Машина</a>
          <a href="#nodes">Датчики на шині</a>
          <a href="#thresholds">Пороги</a>
          <a href="#logs">Запис даних</a>
          <a href="#console">Консоль</a>
          <a href="#pinout">Розпіновка</a>
        </nav>

        <div className="stack">
          {/* ===== Машина ===== */}
          <section className="panel" id="vehicle" aria-labelledby="vehicle-title">
            <form onSubmit={handleVehicleSubmit}>
              <div className="panel-head">
                <h2 id="vehicle-title">Машина</h2>
                {vehicleSavedNote && <span className="tag" data-sev="ok">{vehicleSavedNote}</span>}
              </div>
              <div className="panel-body">
                <div className="form-grid">
                  <div className="field">
                    <span id="vclass-label">Тип машини</span>
                    <div className="seg" role="radiogroup" aria-labelledby="vclass-label">
                      <label>
                        <input
                          type="radio"
                          name="vehicleClass"
                          value="crossover"
                          checked={vehicleClass === 'crossover'}
                          onChange={() => setVehicleClass('crossover')}
                        />
                        Легковик
                      </label>
                      <label>
                        <input
                          type="radio"
                          name="vehicleClass"
                          value="truck"
                          checked={vehicleClass === 'truck'}
                          onChange={() => setVehicleClass('truck')}
                        />
                        Фура
                      </label>
                    </div>
                  </div>

                  <div className="field field-wide">
                    <span id="rig-profile-label">Конфігурація осей</span>
                    <div className="seg" role="radiogroup" aria-labelledby="rig-profile-label">
                      <label>
                        <input
                          type="radio"
                          name="rigProfile"
                          value="mvp_front"
                          checked={rigProfile === 'mvp_front'}
                          onChange={() => setRigProfile('mvp_front')}
                        />
                        MVP (2)
                      </label>
                      <label>
                        <input
                          type="radio"
                          name="rigProfile"
                          value="tractor_4"
                          checked={rigProfile === 'tractor_4'}
                          onChange={() => setRigProfile('tractor_4')}
                        />
                        Тягач (4)
                      </label>
                      <label>
                        <input
                          type="radio"
                          name="rigProfile"
                          value="full_10"
                          checked={rigProfile === 'full_10'}
                          onChange={() => setRigProfile('full_10')}
                        />
                        Фура (10)
                      </label>
                    </div>
                  </div>

                  <label className="field">
                    <span>{isTruck ? 'ID тягача' : 'ID автомобіля'}</span>
                    <input
                      className="input mono"
                      value={tractorId}
                      onChange={(e) => setTractorId(e.target.value)}
                      autoComplete="off"
                      spellCheck="false"
                    />
                  </label>

                  {showTrailer && (
                    <label className="field">
                      <span>ID причепа</span>
                      <input
                        className="input mono"
                        value={trailerId}
                        onChange={(e) => setTrailerId(e.target.value)}
                        autoComplete="off"
                        spellCheck="false"
                      />
                      <small>Змініть, коли перечіпляєте причіп.</small>
                    </label>
                  )}
                </div>

                <div className="checks">
                  <div className="check">
                    <WheelLogoIcon className="icon" />
                    <div>
                      <b>Норма кожного колеса</b>
                      <span>
                        Блок вивчає, як поводиться кожне колесо в перші хвилини руху. Скиньте після ремонту або заміни датчика.
                      </span>
                      <div style={{ marginTop: 8 }}>
                        <button
                          className="btn btn-sm"
                          type="button"
                          onClick={() => postCommand({ action: 'relearn' })}
                        >
                          Вивчити норму заново
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className="form-foot">
                <span className="small muted">
                  Надсилає команди <code>vehicle</code>, <code>tractor</code>
                  {showTrailer ? (
                    <>
                      , <code>trailer</code>
                    </>
                  ) : null}
                </span>
                <button className="btn btn-primary" type="submit">
                  Записати в блок
                </button>
              </div>
            </form>
          </section>

          {/* ===== Датчики на шині ===== */}
          <section className="panel" id="nodes" aria-labelledby="nodes-title">
            <div className="panel-head">
              <h2 id="nodes-title">Датчики на шині</h2>
              <p>
                Блок бачить кожен датчик осі за його ID. Новий датчик можна призначити на потрібну вісь командою <code>map</code>.
              </p>
            </div>
            <div className="table-wrap" style={{ marginTop: 16 }}>
              <table>
                <caption className="visually-hidden">Датчики осей і їхнє призначення</caption>
                <thead>
                  <tr>
                    <th scope="col">Датчик</th>
                    <th scope="col">Вісь</th>
                    <th scope="col">Колеса</th>
                    <th scope="col">Зв&apos;язок</th>
                    <th scope="col" className="r">Дія</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleNodes.map((ax) => {
                    const nodeKey = ax.nodeId || `SLOT_${ax.slot}`;
                    const isEditing = editingNodeId === nodeKey;
                    const wheelsLabel =
                      ax.left.online && ax.right.online
                        ? 'Обидва'
                        : ax.left.online
                          ? 'Ліве'
                          : ax.right.online
                            ? 'Праве'
                            : 'Обидва';
                    return (
                      <tr key={ax.slot}>
                        <th scope="row" className="mono">
                          {ax.nodeId || 'Не виявлено'}
                        </th>
                        <td>
                          {isEditing ? (
                            <select
                              className="select select-sm"
                              style={{ width: 'auto' }}
                              value={nodeSlotDraft}
                              onChange={(e) => setNodeSlotDraft(e.target.value)}
                            >
                              <option value="1">1 · тягач, передня</option>
                              <option value="2">2 · тягач, задня</option>
                              <option value="3">3 · причіп</option>
                              <option value="4">4 · причіп</option>
                              <option value="5">5 · причіп</option>
                            </select>
                          ) : (
                            slotLabel(ax.slot)
                          )}
                        </td>
                        <td>
                          {isEditing ? (
                            <select
                              className="select select-sm"
                              style={{ width: 'auto' }}
                              value={nodeSideDraft}
                              onChange={(e) => setNodeSideDraft(e.target.value)}
                            >
                              <option value="">Обидва</option>
                              <option value="L">Ліве</option>
                              <option value="R">Праве</option>
                            </select>
                          ) : (
                            wheelsLabel
                          )}
                        </td>
                        <td>
                          <span className="tag" data-sev={ax.online ? 'ok' : 'off'}>
                            {ax.online ? "На зв'язку" : 'Немає'}
                          </span>
                        </td>
                        <td className="r">
                          {!ax.nodeId ? (
                            <span className="small muted">—</span>
                          ) : isEditing ? (
                            <div className="row-actions">
                              <button
                                type="button"
                                className="btn btn-sm btn-primary"
                                onClick={() => handleAssignNode(ax.nodeId)}
                              >
                                Зберегти
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-quiet"
                                onClick={() => setEditingNodeId(null)}
                              >
                                Ні
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-sm btn-quiet"
                              onClick={() => {
                                setEditingNodeId(nodeKey);
                                setNodeSlotDraft(String(ax.slot));
                                setNodeSideDraft('');
                              }}
                            >
                              Змінити
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* ===== Пороги ===== */}
          <section className="panel" id="thresholds" aria-labelledby="thr-title">
            <form onSubmit={handleApplyThresholds}>
              <div className="panel-head">
                <h2 id="thr-title">Пороги</h2>
                <span className="small muted num">Версія {cfg?.configVersion ?? 1} у блоці</span>
              </div>
              <div className="panel-body">
                <fieldset>
                  <legend>Температура колеса</legend>
                  <div className="form-grid">
                    <label className="field" data-changed={changedKeys.tempWarnC ? 'true' : 'false'}>
                      <span>Попередження</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.5"
                          value={formState.tempWarnC}
                          onChange={(e) => handleField('tempWarnC', Number(e.target.value))}
                        />
                        <em>°C</em>
                      </span>
                      <small>{fieldMeta('tempWarnC', 70)}</small>
                    </label>
                    <label className="field" data-changed={changedKeys.tempCritC ? 'true' : 'false'}>
                      <span>Критично</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.5"
                          value={formState.tempCritC}
                          onChange={(e) => handleField('tempCritC', Number(e.target.value))}
                        />
                        <em>°C</em>
                      </span>
                      <small>{fieldMeta('tempCritC', 95)}</small>
                    </label>
                  </div>
                </fieldset>

                <fieldset>
                  <legend>Різниця лівого й правого колеса</legend>
                  <p>
                    Головна ознака заклиненого гальма: одне колесо осі гріється, друге ні. Довге гальмування на спуску гріє обидва колеса однаково.
                  </p>
                  <div className="form-grid">
                    <label className="field" data-changed={changedKeys.axleTempDeltaWarnC ? 'true' : 'false'}>
                      <span>Попередження</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.5"
                          value={formState.axleTempDeltaWarnC}
                          onChange={(e) => handleField('axleTempDeltaWarnC', Number(e.target.value))}
                        />
                        <em>°C</em>
                      </span>
                      <small>{fieldMeta('axleTempDeltaWarnC', 18)}</small>
                    </label>
                    <label className="field" data-changed={changedKeys.axleTempDeltaCritC ? 'true' : 'false'}>
                      <span>Критично</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.5"
                          value={formState.axleTempDeltaCritC}
                          onChange={(e) => handleField('axleTempDeltaCritC', Number(e.target.value))}
                        />
                        <em>°C</em>
                      </span>
                      <small>{fieldMeta('axleTempDeltaCritC', 35)}</small>
                    </label>
                  </div>
                </fieldset>

                <fieldset>
                  <legend>Вібрація</legend>
                  <div className="form-grid">
                    <label className="field" data-changed={changedKeys.vibWarnRmsMmS ? 'true' : 'false'}>
                      <span>Попередження</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.1"
                          value={formState.vibWarnRmsMmS}
                          onChange={(e) => handleField('vibWarnRmsMmS', Number(e.target.value))}
                        />
                        <em>мм/с</em>
                      </span>
                      {changedKeys.vibWarnRmsMmS && <small>{fieldMeta('vibWarnRmsMmS', 3.5, 1)}</small>}
                    </label>
                    <label className="field" data-changed={changedKeys.vibCritRmsMmS ? 'true' : 'false'}>
                      <span>Критично</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.1"
                          value={formState.vibCritRmsMmS}
                          onChange={(e) => handleField('vibCritRmsMmS', Number(e.target.value))}
                        />
                        <em>мм/с</em>
                      </span>
                      {changedKeys.vibCritRmsMmS && <small>{fieldMeta('vibCritRmsMmS', 6.5, 1)}</small>}
                    </label>
                    <label className="field" data-changed={changedKeys.vibDeltaRatioWarn ? 'true' : 'false'}>
                      <span>Співвідношення Л/П</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.1"
                          value={formState.vibDeltaRatioWarn}
                          onChange={(e) => handleField('vibDeltaRatioWarn', Number(e.target.value))}
                        />
                        <em>раз</em>
                      </span>
                      {changedKeys.vibDeltaRatioWarn && <small>{fieldMeta('vibDeltaRatioWarn', 2.2, 1)}</small>}
                    </label>
                  </div>
                </fieldset>

                <fieldset>
                  <legend>Ознаки підшипника</legend>
                  <div className="form-grid">
                    <label className="field" data-changed={changedKeys.kurtosisWarn ? 'true' : 'false'}>
                      <span>Куртозис</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.1"
                          value={formState.kurtosisWarn}
                          onChange={(e) => handleField('kurtosisWarn', Number(e.target.value))}
                        />
                      </span>
                      <small>{changedKeys.kurtosisWarn ? fieldMeta('kurtosisWarn', 5.5, 1) : 'Норма близько 3'}</small>
                    </label>
                    <label className="field" data-changed={changedKeys.hfEnergyWarn ? 'true' : 'false'}>
                      <span>Частка ВЧ-енергії</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.02"
                          value={formState.hfEnergyWarn}
                          onChange={(e) => handleField('hfEnergyWarn', Number(e.target.value))}
                        />
                      </span>
                      {changedKeys.hfEnergyWarn && <small>{fieldMeta('hfEnergyWarn', 0.56, 2)}</small>}
                    </label>
                    <label className="field" data-changed={changedKeys.zScoreWarn ? 'true' : 'false'}>
                      <span>Відхилення: увага</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.1"
                          value={formState.zScoreWarn}
                          onChange={(e) => handleField('zScoreWarn', Number(e.target.value))}
                        />
                        <em>σ</em>
                      </span>
                      {changedKeys.zScoreWarn && <small>{fieldMeta('zScoreWarn', 3.5, 1)}</small>}
                    </label>
                    <label className="field" data-changed={changedKeys.zScoreCrit ? 'true' : 'false'}>
                      <span>Відхилення: критично</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="0.5"
                          value={formState.zScoreCrit}
                          onChange={(e) => handleField('zScoreCrit', Number(e.target.value))}
                        />
                        <em>σ</em>
                      </span>
                      {changedKeys.zScoreCrit && <small>{fieldMeta('zScoreCrit', 6, 1)}</small>}
                    </label>
                  </div>
                </fieldset>

                <fieldset>
                  <legend>Час підтвердження</legend>
                  <p>
                    Скільки відхилення має триматися, перш ніж водій побачить сигнал. Відсікає удари в ями й бруківку.
                  </p>
                  <div className="form-grid">
                    <label className="field" data-changed={changedKeys.yellowConfirmSec ? 'true' : 'false'}>
                      <span>Жовтий рівень</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="1"
                          value={formState.yellowConfirmSec}
                          onChange={(e) => handleField('yellowConfirmSec', Number(e.target.value))}
                        />
                        <em>с</em>
                      </span>
                      {changedKeys.yellowConfirmSec && <small>{fieldMeta('yellowConfirmSec', 60)}</small>}
                    </label>
                    <label className="field" data-changed={changedKeys.redConfirmSec ? 'true' : 'false'}>
                      <span>Червоний рівень</span>
                      <span className="input-unit">
                        <input
                          className="input"
                          type="number"
                          step="1"
                          value={formState.redConfirmSec}
                          onChange={(e) => handleField('redConfirmSec', Number(e.target.value))}
                        />
                        <em>с</em>
                      </span>
                      {changedKeys.redConfirmSec && <small>{fieldMeta('redConfirmSec', 5)}</small>}
                    </label>
                  </div>

                  <div className="checks">
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={formState.autoBaselineEnabled}
                        onChange={(e) => handleField('autoBaselineEnabled', e.target.checked)}
                      />
                      <div>
                        <b>Порівнювати з нормою колеса</b>
                        <span>Сигнал, коли колесо поводиться інакше, ніж зазвичай на цій машині.</span>
                      </div>
                    </label>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={formState.shadowModeEnabled}
                        onChange={(e) => handleField('shadowModeEnabled', e.target.checked)}
                      />
                      <div>
                        <b>Тіньовий запис</b>
                        <span>Записує ранні слабкі відхилення в журнал, водій їх не бачить.</span>
                      </div>
                    </label>
                  </div>
                </fieldset>
              </div>

              <div className="form-foot">
                <span className="small muted num">
                  {changedCount > 0 ? `Змінено ${changedCount} знач.` : 'Усі пороги синхронізовано'}
                </span>
                <div className="inline-row" style={{ flexWrap: 'wrap' }}>
                  {changedCount > 0 && (
                    <button className="btn btn-quiet" type="button" onClick={handleResetThresholds}>
                      Скасувати зміни
                    </button>
                  )}
                  <button className="btn" type="submit">
                    Застосувати в стенді
                  </button>
                  <button className="btn btn-primary" type="button" onClick={handlePushToS3}>
                    Надіслати в блок
                  </button>
                </div>
              </div>
            </form>
          </section>

          {/* ===== Запис даних ===== */}
          <section className="panel" id="logs" aria-labelledby="logs-title">
            <div className="panel-head">
              <h2 id="logs-title">Запис даних</h2>
              <p>
                Що датчики осей надсилають у порт. Для звичайної роботи досить ознак, сирий сигнал потрібен для навчання моделі.
              </p>
            </div>
            <div className="panel-body">
              <div className="checks" style={{ marginTop: 0 }} role="radiogroup" aria-label="Режим запису">
                <label className="check">
                  <input
                    type="radio"
                    name="logMode"
                    value="features"
                    checked={activeLogMode === 'features'}
                    onChange={() => setLogMode('features')}
                  />
                  <div>
                    <b>Ознаки</b>
                    <span>Температура, вібрація, частота, куртозис. Рядок на секунду (~15 КБ/хв).</span>
                  </div>
                </label>
                <label className="check">
                  <input
                    type="radio"
                    name="logMode"
                    value="features_fft"
                    checked={activeLogMode === 'features_fft'}
                    onChange={() => setLogMode('features_fft')}
                  />
                  <div>
                    <b>Ознаки й спектр</b>
                    <span>Додає 32 смуги спектра вібрації (~45 КБ/хв).</span>
                  </div>
                </label>
                <label className="check">
                  <input
                    type="radio"
                    name="logMode"
                    value="raw_adc"
                    checked={activeLogMode === 'raw_adc'}
                    onChange={() => setLogMode('raw_adc')}
                  />
                  <div>
                    <b>Сирий сигнал</b>
                    <span>9 тис. відліків на секунду. Великий обсяг (~320 КБ/хв), лише для коротких записів.</span>
                  </div>
                </label>
              </div>
            </div>
          </section>

          {/* ===== Консоль ===== */}
          <section className="panel" id="console" aria-labelledby="console-title">
            <div className="panel-head">
              <h2 id="console-title">Консоль</h2>
              <select
                className="select select-sm"
                style={{ width: 'auto' }}
                aria-label="Цільовий порт консолі"
                value={cliTarget}
                onChange={(e) => setCliTarget(e.target.value)}
              >
                <option value="all">Усі (USB + Логер + Wi-Fi)</option>
                <option value="logger">Тільки Логер (127.0.0.1)</option>
                <option value="1">Тільки USB 1</option>
                <option value="2">Тільки USB 2</option>
              </select>
              <p>Текстові повідомлення блоку й ручні команди. Стрілки ↑ / ↓ гортають історію.</p>
            </div>
            <div className="panel-body">
              <div
                className="inline-row"
                style={{ flexWrap: 'wrap', marginBottom: 12, gap: 8, alignItems: 'center' }}
              >
                <label className="small muted" htmlFor="logger-ws-url">
                  Логер (127.0.0.1):
                </label>
                <input
                  id="logger-ws-url"
                  className="input mono"
                  style={{ maxWidth: 260 }}
                  value={loggerUrlDraft}
                  onChange={(e) => setLoggerUrlDraft(e.target.value)}
                  placeholder="ws://127.0.0.1:8765/ws"
                  autoComplete="off"
                  spellCheck="false"
                />
                {loggerMeta.connected || loggerMeta.connecting ? (
                  <button className="btn btn-sm" type="button" onClick={() => disconnectLogger()}>
                    Відключити логер
                  </button>
                ) : (
                  <button
                    className="btn btn-sm btn-primary"
                    type="button"
                    onClick={() => connectLogger(loggerUrlDraft)}
                  >
                    Підключити логер
                  </button>
                )}
                <span className="tag" data-sev={loggerMeta.connected ? 'ok' : loggerMeta.error ? 'warn' : 'off'}>
                  {loggerMeta.connected
                    ? `Онлайн · ${loggerMeta.rxCount} рядків`
                    : loggerMeta.connecting
                      ? 'Підключення…'
                      : 'Вимкнено'}
                </span>
                {loggerMeta.error && <span className="small muted">{loggerMeta.error}</span>}
              </div>

              <pre className="console" ref={consoleRef} tabIndex={0} aria-label="Вивід блоку">
                {mergedLogs.length === 0 ? (
                  <span className="t">Очікування повідомлень блоку або команд…</span>
                ) : (
                  mergedLogs.map((m, idx) => {
                    const isCmd = m.tag === 'CLI' || m.tag === 'CMD->ESP';
                    const isWarn = m.tag === 'ERR' || m.tag === 'TICKET';
                    return (
                      <div key={`${m.ts}-${idx}`}>
                        <span className="t">{fmtUtcTime(m.ts)}</span>{' '}
                        <span className={isCmd ? 'in' : isWarn ? 'w' : ''}>
                          [{m.tag}] {m.text}
                        </span>
                      </div>
                    );
                  })
                )}
              </pre>

              <form className="console-input" onSubmit={handleRawSubmit}>
                <label className="visually-hidden" htmlFor="cmd">Команда</label>
                <input
                  className="input"
                  id="cmd"
                  name="cmd"
                  placeholder="status, slot 1, ble on, cfg {...}"
                  autoComplete="off"
                  spellCheck="false"
                  value={rawInput}
                  onChange={(e) => setRawInput(e.target.value)}
                  onKeyDown={handleRawKeyDown}
                />
                <button className="btn btn-primary" type="submit">
                  Надіслати
                </button>
              </form>

              <div className="quick" aria-label="Швидкі команди">
                {['status', 'sd', 'disp', s3.bleActive ? 'ble off' : 'ble on', 'sim', 'dump', 'relearn', 'reset'].map(
                  (cmd) => (
                    <button
                      key={cmd}
                      className="btn btn-sm"
                      type="button"
                      onClick={() => sendCliCommand(cmd, cliTarget)}
                    >
                      {cmd}
                    </button>
                  )
                )}
              </div>
            </div>
          </section>

          {/* ===== Розпіновка (згорнутий довідник) ===== */}
          <details className="disclosure" id="pinout">
            <summary>
              <span>Розпіновка модулів GPIO (довідник стенду)</span>
              <span className="small muted">
                L: {getVibShort(ms.frontLeft.vib)} · R: {getVibShort(ms.frontRight.vib)} · S3: {getS3ModeShort(ms.s3Master.mode)}
              </span>
            </summary>
            <div className="disclosure-body stack-sm">
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Модуль / Сигнал</th>
                      <th>GPIO</th>
                      <th>Примітка</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="group">
                      <th colSpan={3}>T1-L · Ліве переднє ({getVibShort(ms.frontLeft.vib)} + {getTempShort(ms.frontLeft.temp)})</th>
                    </tr>
                    {buildWheelPinRows('T1-L', ms.frontLeft).map(([sig, gpio, note]) => (
                      <tr key={`L-${sig}`}>
                        <td>{sig}</td>
                        <td className="mono">{gpio}</td>
                        <td className="muted">{note}</td>
                      </tr>
                    ))}
                    <tr className="group">
                      <th colSpan={3}>T1-R · Праве переднє ({getVibShort(ms.frontRight.vib)} + {getTempShort(ms.frontRight.temp)})</th>
                    </tr>
                    {buildWheelPinRows('T1-R', ms.frontRight).map(([sig, gpio, note]) => (
                      <tr key={`R-${sig}`}>
                        <td>{sig}</td>
                        <td className="mono">{gpio}</td>
                        <td className="muted">{note}</td>
                      </tr>
                    ))}
                    <tr className="group">
                      <th colSpan={3}>ESP32-S3 Master ({getS3LinkShort(ms.s3Master.link)})</th>
                    </tr>
                    <tr>
                      <td>Прийом телеметрії</td>
                      <td className="mono">{ms.s3Master.link === 'can_500k' ? 'GPIO4 / GPIO5' : 'USB-C / Wi-Fi'}</td>
                      <td className="muted">{getS3LinkShort(ms.s3Master.link)}</td>
                    </tr>
                    <tr>
                      <td>Mini-LED + Зумер</td>
                      <td className="mono">GPIO6, 7, 14, 15</td>
                      <td className="muted">Зелений / Жовтий / Червоний + код колеса</td>
                    </tr>
                    <tr>
                      <td>LTE SIM7600</td>
                      <td className="mono">GPIO17 / GPIO18</td>
                      <td className="muted">UART TX/RX · HTTPS ANOMALY_BURST</td>
                    </tr>
                    <tr>
                      <td>Кнопка BLE 15 хв</td>
                      <td className="mono">GPIO0</td>
                      <td className="muted">Сервісний режим для СТО</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </details>
        </div>
      </div>
    </>
  );
}
