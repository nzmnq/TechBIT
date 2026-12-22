import React from 'react';
import { Link } from 'react-router-dom';
import {
  REASON_LABELS,
  SEVERITY_LABELS,
  fmtInt,
  fmtUaNum,
  fmtUtcTime,
  severityToTagSev,
  useWorkbench,
} from '../context/WorkbenchContext';
import {
  AlertIcon,
  BleIcon,
  CanIcon,
  CheckCircleIcon,
  DownloadIcon,
  LteIcon,
  PlayIcon,
  PlugIcon,
  RotateCcwIcon,
  SdIcon,
  VolumeOffIcon,
  VolumeOnIcon,
} from '../components/Icons';
import LiveCharts from '../components/LiveCharts';

function wheelSev(side) {
  if (!side || !side.online) return 'off';
  if (side.severity === 'RED') return 'crit';
  if (side.severity === 'YELLOW') return 'warn';
  return 'ok';
}

function axleSev(axle, cfg) {
  if (!axle?.online) return 'off';
  if (axle.redLatched || axle.tempDeltaC >= (cfg.axleTempDeltaCritC ?? 35)) return 'crit';
  if (axle.yellowLatched || axle.tempDeltaC >= (cfg.axleTempDeltaWarnC ?? 18)) return 'warn';
  return 'ok';
}

function WheelTile({ side, selected, onSelect }) {
  const sev = wheelSev(side);
  const online = Boolean(side?.online);
  const stateTitle =
    sev === 'crit' ? 'Критично' : sev === 'warn' ? 'Увага' : sev === 'ok' ? 'Норма' : 'Немає зв’язку';

  return (
    <button
      type="button"
      className="wheel"
      data-sev={sev}
      aria-pressed={selected}
      onClick={() => onSelect(side.code)}
    >
      <div className="wheel-top">
        <span className="wheel-code">{side.code}</span>
        <span className="wheel-state" title={stateTitle} />
      </div>
      <span className="wheel-temp">
        {online && side.tempC !== null ? (
          <>
            {fmtUaNum(side.tempC, 1)}
            <small>°C</small>
          </>
        ) : (
          '—'
        )}
      </span>
      <span className="wheel-vib">
        {online ? `${fmtUaNum(side.rmsMmS, 2)} мм/с` : 'немає зв’язку'}
      </span>
    </button>
  );
}

export default function SensorsPage() {
  const {
    state,
    hasLiveConnection,
    selectedWheel,
    setSelectedWheel,
    serialSupported,
    toggleSerialPort,
    loggerMeta,
    toggleLogger,
    postCommand,
  } = useWorkbench();

  const cfg = state?.config || {
    rigProfile: 'mvp_front',
    vehicleClass: 'crossover',
    tempWarnC: 70,
    tempCritC: 95,
    axleTempDeltaWarnC: 18,
    axleTempDeltaCritC: 35,
    yellowConfirmSec: 60,
    configVersion: 1,
  };
  const profile = state?.profile || { id: 'mvp_front', slots: [1], hasBridge: false, expectedWheels: 2 };
  const ind = state?.indicator || {
    driverSeverity: 'STANDBY',
    wheelCode: '—',
    buzzerOn: false,
    roughRoadActive: false,
    activeAxles: 0,
    activeWheels: 0,
    expectedWheels: 2,
  };
  const s3 = state?.s3Master || {
    online: false,
    deviceId: 'S3_MASTER_MVP',
    fw: '2.3.0-mvp',
    bleActive: false,
    lteOnline: false,
    sdMounted: false,
    sdEvents: 0,
    canRx: 0,
    timeSet: false,
    pendingQueue: 0,
    blackBoxRecs: 0,
    buzzerMuted: false,
  };
  const source = state?.source || { mode: 'waiting', packetCount: 0, packetsPerSec: 0, wifiUrls: [] };
  const axles = state?.axles || [];

  const visibleAxles = axles.filter((a) => profile.slots.includes(a.slot));
  const tractorAxles = visibleAxles.filter((a) => a.asset === 'tractor');
  const trailerAxles = visibleAxles.filter((a) => a.asset === 'trailer');
  const showTrailer = Boolean(profile.hasBridge || trailerAxles.some((a) => a.online));
  const isTruck = cfg.vehicleClass === 'truck';

  const totalCanRx =
    s3.canRx > 0
      ? s3.canRx
      : visibleAxles.reduce((sum, ax) => sum + (ax.can?.tx || ax.rxCount || 0), 0);

  const alertData = (() => {
    if (ind.driverSeverity === 'RED') {
      return {
        sev: 'crit',
        tag: 'Червоний',
        title: `Критично: колесо ${ind.wheelCode}`,
        desc: ind.buzzerOn
          ? 'Зумер увімкнено. Перевірте вузол негайно.'
          : 'Критичне відхилення підтверджено (зумер приглушено).',
      };
    }
    if (ind.driverSeverity === 'YELLOW') {
      const flaggedAxle = visibleAxles.find(
        (a) => a.left.code === ind.wheelCode || a.right.code === ind.wheelCode
      );
      const reasonText = flaggedAxle ? REASON_LABELS[flaggedAxle.lastReason] || flaggedAxle.lastReason : '';
      return {
        sev: 'warn',
        tag: 'Жовтий',
        title: `Увага: відхилення на колесі ${ind.wheelCode}`,
        desc: `${reasonText ? `${reasonText}. ` : ''}Тримається понад ${cfg.yellowConfirmSec ?? 60} с. Водій бачить жовтий сигнал.`,
      };
    }
    if (ind.driverSeverity === 'GREEN') {
      return {
        sev: 'ok',
        tag: 'Зелений',
        title: 'Усі колеса в нормі',
        desc: ind.roughRoadActive
          ? 'Розпізнано нерівну дорогу — хибні вібраційні тривоги подавлено.'
          : 'Датчики на зв’язку, температура й вібрація в межах порогів.',
      };
    }
    return {
      sev: 'off',
      tag: 'Очікування',
      title: 'Очікування телеметрії від датчиків',
      desc: 'Підключіть датчики коліс або запустіть симулятор на сторінці «Тест».',
    };
  })();

  const expectedAxles = visibleAxles.length;
  const activeAxlesCount = visibleAxles.filter((a) => a.online).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Датчики</h1>
          <p>
            {hasLiveConnection
              ? 'Стан головного блоку й кожного колеса. Оновлюється в реальному часі.'
              : 'Підключіть головний блок, і панель сама визначить машину й доступні модулі.'}
          </p>
        </div>
        {hasLiveConnection && (
          <p className="small muted num">
            Останній пакет <time dateTime={state?.tsUtc || ''}>{fmtUtcTime(state?.tsUtc)} UTC</time> · №
            {fmtInt(source.packetCount)}
          </p>
        )}
      </div>

      {!hasLiveConnection ? (
        <section className="panel connect" aria-labelledby="connect-title">
          <div>
            <h2 id="connect-title">Підключіть головний блок</h2>
            <p>
              Після підключення панель прочитає з блоку тип машини, кількість осей і модулі, а потім покаже лише те, що є на цій машині.
            </p>
            <ol className="steps">
              <li>
                <div>
                  <b>З&apos;єднайте блок із комп&apos;ютером кабелем USB-C</b>
                  <span>Порт на платі головного блоку, поруч із роз&apos;ємом CAN.</span>
                </div>
              </li>
              <li>
                <div>
                  <b>Натисніть «Підключити порт» і виберіть пристрій</b>
                  <span>У списку він називається USB JTAG/serial або CP210x. Швидкість 115200.</span>
                </div>
              </li>
              <li>
                <div>
                  <b>Зачекайте кілька секунд</b>
                  <span>Блок надсилає стан раз на секунду. Перший пакет приходить одразу.</span>
                </div>
              </li>
            </ol>
          </div>

          <div className="connect-side">
            {serialSupported ? (
              <button
                className="btn btn-primary"
                type="button"
                onClick={() => toggleSerialPort(1)}
              >
                <PlugIcon />
                <span>Підключити порт</span>
              </button>
            ) : (
              <p className="notice" role="note">
                <AlertIcon />
                <span>Цей браузер не працює з COM-портом. Відкрийте панель у Chrome або Edge на комп&apos;ютері.</span>
              </p>
            )}

            <button
              className="btn"
              type="button"
              onClick={toggleLogger}
            >
              <PlugIcon />
              <span>{loggerMeta.connecting ? 'Підключення до логера…' : 'Логер на цьому ПК (127.0.0.1)'}</span>
            </button>
            {loggerMeta.error && (
              <p className="small muted" role="alert" style={{ margin: 0 }}>
                {loggerMeta.error}
              </p>
            )}

            <button
              className="btn"
              type="button"
              onClick={() => postCommand({ action: 'simulator', enabled: true, scenario: 'smooth' })}
            >
              <PlayIcon />
              <span>Запустити симулятор</span>
            </button>

            <Link className="btn btn-quiet btn-sm" to="/test">
              Відкрити сторінку «Тест» →
            </Link>

            <dl>
              <dt>Швидкість</dt>
              <dd className="num">115200</dd>
              <dt>Формат</dt>
              <dd>JSON, рядок на пакет</dd>
              <dt>Браузер</dt>
              <dd>Chrome, Edge</dd>
            </dl>
          </div>
        </section>
      ) : (
        <div className="stack">
          <section className="alert" data-sev={alertData.sev} role="status">
            <span className="alert-icon">
              {alertData.sev === 'ok' ? <CheckCircleIcon /> : <AlertIcon />}
            </span>
            <div className="alert-text">
              <strong>{alertData.title}</strong>
              <span>{alertData.desc}</span>
            </div>
            <div className="alert-actions">
              {(ind.driverSeverity === 'RED' || s3.buzzerMuted) && (
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-pressed={s3.buzzerMuted}
                  onClick={() => postCommand({ action: 'mute' })}
                >
                  {s3.buzzerMuted ? <VolumeOffIcon /> : <VolumeOnIcon />}
                  <span>{s3.buzzerMuted ? 'Зумер вимкнено' : 'Приглушити'}</span>
                </button>
              )}
              {(ind.driverSeverity === 'RED' || ind.driverSeverity === 'YELLOW') && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => postCommand({ action: 'reset' })}
                >
                  <RotateCcwIcon />
                  <span>Скинути</span>
                </button>
              )}
              <span className="tag" data-sev={alertData.sev}>
                {alertData.tag}
              </span>
            </div>
          </section>

          <div className="overview">
            {/* Схема осей і коліс */}
            <section className="panel" aria-labelledby="rig-title">
              <div className="panel-head">
                <h2 id="rig-title">Осі й колеса</h2>
                <span className="small muted num">
                  {expectedAxles} {expectedAxles === 1 ? 'вісь' : expectedAxles < 5 ? 'осі' : 'осей'} ·{' '}
                  {profile.expectedWheels} {profile.expectedWheels < 5 ? 'колеса' : 'коліс'}
                </span>
              </div>
              <div className="panel-body rig">
                <div className="rig-unit">
                  <h3>
                    <span>{isTruck ? 'Тягач' : 'Автомобіль'}</span>
                    <span className="mono">{state?.tractorId || 'SANTA_FE_MVP'}</span>
                  </h3>
                  <div className="rig-body">
                    {tractorAxles.map((ax) => {
                      const bothOnline = ax.left.online && ax.right.online;
                      return (
                        <div className="axle" key={ax.slot} data-sev={axleSev(ax, cfg)}>
                          <WheelTile
                            side={ax.left}
                            selected={selectedWheel === ax.left.code}
                            onSelect={setSelectedWheel}
                          />
                          <div className="axle-link">
                            <span className="axle-name">вісь {ax.slot}</span>
                            <span className="axle-delta">
                              {bothOnline ? `Δ ${fmtUaNum(ax.tempDeltaC, 1)}°` : 'Δ —'}
                            </span>
                          </div>
                          <WheelTile
                            side={ax.right}
                            selected={selectedWheel === ax.right.code}
                            onSelect={setSelectedWheel}
                          />
                        </div>
                      );
                    })}
                  </div>
                </div>

                {showTrailer && trailerAxles.length > 0 && (
                  <div className="rig-unit">
                    <h3>
                      <span>Причіп</span>
                      <span className="mono">{state?.trailerId || 'TL_042'}</span>
                    </h3>
                    <div className="rig-body">
                      {trailerAxles.map((ax) => {
                        const bothOnline = ax.left.online && ax.right.online;
                        return (
                          <div className="axle" key={ax.slot} data-sev={axleSev(ax, cfg)}>
                            <WheelTile
                              side={ax.left}
                              selected={selectedWheel === ax.left.code}
                              onSelect={setSelectedWheel}
                            />
                            <div className="axle-link">
                              <span className="axle-name">вісь {ax.slot}</span>
                              <span className="axle-delta">
                                {bothOnline ? `Δ ${fmtUaNum(ax.tempDeltaC, 1)}°` : 'Δ —'}
                              </span>
                            </div>
                            <WheelTile
                              side={ax.right}
                              selected={selectedWheel === ax.right.code}
                              onSelect={setSelectedWheel}
                            />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            </section>

            {/* Головний блок і модулі */}
            <section className="panel" aria-labelledby="device-title">
              <div className="panel-head">
                <h2 id="device-title">Головний блок</h2>
                <span className="tag" data-sev={s3.online || activeAxlesCount > 0 ? 'ok' : 'off'}>
                  {s3.online || activeAxlesCount > 0 ? "На зв'язку" : 'Очікування'}
                </span>
              </div>
              <div className="panel-body">
                <dl className="facts">
                  <div>
                    <dt>Машина</dt>
                    <dd>{isTruck ? 'Фура, 40 т' : 'Легковик (MVP)'}</dd>
                  </div>
                  <div>
                    <dt>Датчиків на зв&apos;язку</dt>
                    <dd className="num">
                      {activeAxlesCount} з {expectedAxles}
                    </dd>
                  </div>
                  <div>
                    <dt>ID блоку</dt>
                    <dd className="mono">{s3.deviceId || state?.deviceId || 'S3_MASTER_MVP'}</dd>
                  </div>
                  <div>
                    <dt>Прошивка</dt>
                    <dd className="mono">{s3.fw || '2.3.0-mvp'}</dd>
                  </div>
                  <div>
                    <dt>{isTruck ? 'Тягач' : 'Авто'}</dt>
                    <dd className="mono">{state?.tractorId || 'SANTA_FE_MVP'}</dd>
                  </div>
                  {showTrailer && (
                    <div>
                      <dt>Причіп</dt>
                      <dd className="mono">{state?.trailerId || 'TL_042'}</dd>
                    </div>
                  )}
                  <div>
                    <dt>Час блоку</dt>
                    <dd>{s3.timeSet ? 'Синхронізовано' : 'Локальний'}</dd>
                  </div>
                  <div>
                    <dt>Налаштування</dt>
                    <dd className="num">Версія {cfg.configVersion ?? 1}</dd>
                  </div>
                  <div>
                    <dt>Чорна скринька</dt>
                    <dd className="num">{fmtInt(s3.blackBoxRecs)} записів</dd>
                  </div>
                  {s3.health && (
                    <>
                      <div>
                        <dt>Цикл loop()</dt>
                        <dd className="num">{fmtInt(s3.health.maxLoopMs)} мс</dd>
                      </div>
                      <div>
                        <dt>Вільна пам&apos;ять</dt>
                        <dd className="num">{fmtInt(Math.round((s3.health.freeHeap || 0) / 1024))} КБ</dd>
                      </div>
                    </>
                  )}
                </dl>

                <ul className="modules" aria-label="Модулі блоку">
                  {(() => {
                    const hCan = s3.health?.can || null;
                    const canWarn = Boolean(
                      hCan &&
                        (hCan.dropped > 0 || hCan.busOff > 0 || hCan.rxMissed > 0 || hCan.rxOverrun > 0)
                    );
                    const hasCanInfo = totalCanRx > 0 || Boolean(hCan);
                    const canDesc = hCan
                      ? `${fmtInt(totalCanRx)} кадрів · drop ${fmtInt(hCan.dropped)} · bus-off ${fmtInt(hCan.busOff)}${
                          hCan.rxMissed > 0 || hCan.rxOverrun > 0
                            ? ` · miss ${fmtInt(hCan.rxMissed)} / ovr ${fmtInt(hCan.rxOverrun)}`
                            : ''
                        }`
                      : totalCanRx > 0
                        ? `${fmtInt(totalCanRx)} кадрів прийнято`
                        : 'Кадрів ще не зафіксовано';
                    const canTagText = canWarn ? 'Помилки' : totalCanRx > 0 ? 'Працює' : 'Немає';
                    const canTagSev = canWarn ? 'warn' : totalCanRx > 0 ? 'ok' : 'off';
                    return (
                      <li data-available={hasCanInfo ? 'true' : 'false'}>
                        <CanIcon />
                        <div>
                          <b>Шина CAN</b>
                          <span className="num">{canDesc}</span>
                        </div>
                        <span className="tag" data-sev={canTagSev}>
                          {canTagText}
                        </span>
                      </li>
                    );
                  })()}

                  <li data-available={s3.bleActive ? 'true' : 'false'}>
                    <BleIcon />
                    <div>
                      <b>Bluetooth</b>
                      <span>
                        {s3.bleActive
                          ? 'Сервісний режим, вимкнеться через 15 хв'
                          : 'Вимкнено або не виявлено на цьому блоці'}
                      </span>
                    </div>
                    <span className="tag" data-sev={s3.bleActive ? 'info' : 'off'}>
                      {s3.bleActive ? 'Увімкнено' : 'Немає'}
                    </span>
                  </li>

                  <li data-available={s3.lteOnline ? 'true' : 'false'}>
                    <LteIcon />
                    <div>
                      <b>Мобільний зв&apos;язок LTE</b>
                      <span className="num">
                        {s3.lteOnline
                          ? `На зв'язку, у черзі ${s3.pendingQueue || 0} пакетів`
                          : 'Модем не відповів. Дані лишаються на блоці'}
                      </span>
                    </div>
                    <span className="tag" data-sev={s3.lteOnline ? 'ok' : 'off'}>
                      {s3.lteOnline ? 'Працює' : 'Немає'}
                    </span>
                  </li>

                  <li data-available={s3.sdMounted ? 'true' : 'false'}>
                    <SdIcon />
                    <div>
                      <b>Карта пам&apos;яті</b>
                      <span className="num">
                        {s3.sdMounted
                          ? `Записано ${fmtInt(s3.sdEvents)} подій`
                          : 'Карту не вставлено'}
                      </span>
                    </div>
                    <span className="tag" data-sev={s3.sdMounted ? 'ok' : 'off'}>
                      {s3.sdMounted ? 'Працює' : 'Немає'}
                    </span>
                  </li>
                </ul>
              </div>
            </section>
          </div>

          {/* Спільний графік усіх коліс + спектр Фур'є */}
          <LiveCharts layout="wide" />

          {/* Таблиця показників по колесах */}
          <section className="panel" aria-labelledby="table-title">
            <div className="panel-head">
              <h2 id="table-title">Показники по колесах</h2>
              <a className="btn btn-sm" href="/api/export.csv" download="techbit_v2_ground_truth.csv">
                <DownloadIcon />
                <span>Завантажити CSV</span>
              </a>
            </div>
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="grouped">
                <caption className="visually-hidden">
                  Температура, вібрація й ознаки для кожного колеса
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Колесо</th>
                    <th scope="col" className="r">Темп., °C</th>
                    <th scope="col" className="r">Δ Л/П, °C</th>
                    <th scope="col" className="r">Вібрація, мм/с</th>
                    <th scope="col" className="r">Частота, Гц</th>
                    <th scope="col" className="r">Куртозис</th>
                    <th scope="col" className="r">Відхил., σ</th>
                    <th scope="col">Стан</th>
                    <th scope="col" className="r">Пакети / втрати</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleAxles.map((ax) => {
                    const bothOnline = ax.left.online && ax.right.online;
                    const deltaHot = bothOnline && ax.tempDeltaC >= (cfg.axleTempDeltaWarnC ?? 18);
                    const deltaCrit = bothOnline && ax.tempDeltaC >= (cfg.axleTempDeltaCritC ?? 35);

                    const renderReasonCell = (side) => {
                      if (!side.online) return <span className="muted">Немає зв&apos;язку</span>;
                      if (side.severity === 'GREEN') return 'Норма';
                      const sev = severityToTagSev(side.severity);
                      const text =
                        ax.lastReason && ax.lastReason !== 'NORMAL'
                          ? REASON_LABELS[ax.lastReason] || ax.lastReason
                          : SEVERITY_LABELS[side.severity] || side.severity;
                      return (
                        <span className="tag" data-sev={sev}>
                          {text}
                        </span>
                      );
                    };

                    const tempClass = (side) => {
                      if (!side.online || side.tempC === null) return 'r';
                      if (side.tempC >= (cfg.tempCritC ?? 95)) return 'r crit';
                      if (side.tempC >= (cfg.tempWarnC ?? 70) || (deltaHot && ax.hotSide === side.side)) return 'r hot';
                      return 'r';
                    };

                    return (
                      <React.Fragment key={ax.slot}>
                        <tr className="group">
                          <th colSpan={9} scope="colgroup">
                            Вісь {ax.slot}
                            {ax.asset === 'trailer' ? ' · причіп' : ''} · датчик{' '}
                            <span className="mono">{ax.nodeId || 'не підключено'}</span>
                          </th>
                        </tr>
                        <tr>
                          <th scope="row" className="mono">{ax.left.code}</th>
                          <td className={tempClass(ax.left)}>
                            {ax.left.online && ax.left.tempC !== null ? fmtUaNum(ax.left.tempC, 1) : '—'}
                          </td>
                          <td
                            className={`r${deltaCrit ? ' crit' : deltaHot ? ' hot' : ''}`}
                            rowSpan={2}
                          >
                            {bothOnline ? fmtUaNum(ax.tempDeltaC, 1) : '—'}
                          </td>
                          <td className="r">{ax.left.online ? fmtUaNum(ax.left.rmsMmS, 2) : '—'}</td>
                          <td className="r">{ax.left.online ? Math.round(ax.left.fDomHz || 0) : '—'}</td>
                          <td className="r">{ax.left.online ? fmtUaNum(ax.left.kurtosis, 1) : '—'}</td>
                          <td className="r">
                            {ax.left.online && ax.left.baseline?.ready
                              ? fmtUaNum(ax.left.baseline.lastZScore, 1)
                              : '—'}
                          </td>
                          <td>{renderReasonCell(ax.left)}</td>
                          <td className="r" rowSpan={2}>
                            {fmtInt(ax.rxCount)} / {fmtInt(ax.lostCount || 0)}
                          </td>
                        </tr>
                        <tr>
                          <th scope="row" className="mono">{ax.right.code}</th>
                          <td className={tempClass(ax.right)}>
                            {ax.right.online && ax.right.tempC !== null ? fmtUaNum(ax.right.tempC, 1) : '—'}
                          </td>
                          <td className="r">{ax.right.online ? fmtUaNum(ax.right.rmsMmS, 2) : '—'}</td>
                          <td className="r">{ax.right.online ? Math.round(ax.right.fDomHz || 0) : '—'}</td>
                          <td className="r">{ax.right.online ? fmtUaNum(ax.right.kurtosis, 1) : '—'}</td>
                          <td className="r">
                            {ax.right.online && ax.right.baseline?.ready
                              ? fmtUaNum(ax.right.baseline.lastZScore, 1)
                              : '—'}
                          </td>
                          <td>{renderReasonCell(ax.right)}</td>
                        </tr>
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
