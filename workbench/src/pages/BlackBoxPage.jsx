import React, { useMemo, useState } from 'react';
import {
  REASON_LABELS,
  RESOLUTION_LABELS,
  RESOLUTION_OPTIONS,
  SEVERITY_LABELS,
  fmtInt,
  fmtUaNum,
  fmtUtcDateTime,
  fmtUtcTime,
  severityToTagSev,
  useWorkbench,
} from '../context/WorkbenchContext';
import {
  AlertIcon,
  CheckIcon,
  CopyIcon,
  DownloadIcon,
  IconSwap,
} from '../components/Icons';

function decodeBurstSamples(b64) {
  if (!b64) return [];
  try {
    const raw = atob(b64);
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch (_) {
    return [];
  }
}

export default function BlackBoxPage() {
  const { state, hasLiveConnection, postCommand } = useWorkbench();
  const [filter, setFilter] = useState('all');
  const [draftResolutions, setDraftResolutions] = useState({});
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [viewerMode, setViewerMode] = useState('json');
  const [copiedJson, setCopiedJson] = useState(false);

  const incidents = state?.incidents || [];
  const bursts = state?.burstEvents || [];
  const s3 = state?.s3Master || { sdMounted: false, sdEvents: 0 };
  const cfg = state?.config || { yellowConfirmSec: 60, redConfirmSec: 5 };

  const openCount = incidents.filter((i) => i.status === 'OPEN').length;
  const closedCount = incidents.filter((i) => i.status === 'CLOSED').length;

  const filteredIncidents = useMemo(() => {
    if (filter === 'open') return incidents.filter((i) => i.status === 'OPEN');
    if (filter === 'closed') return incidents.filter((i) => i.status === 'CLOSED');
    return incidents;
  }, [incidents, filter]);

  const safeIdx = Math.min(selectedIdx, Math.max(0, bursts.length - 1));
  const activeBurst = bursts[safeIdx] || null;
  const decodedSamples = useMemo(
    () => (activeBurst ? decodeBurstSamples(activeBurst.burst_samples_base64) : []),
    [activeBurst]
  );

  const handleCloseIncident = (e, ticketId) => {
    e.preventDefault();
    const code = draftResolutions[ticketId];
    if (!code) return;
    postCommand({
      action: 'resolve_ticket',
      ticketId,
      resolutionCode: code,
    });
  };

  const handleCopyJson = async () => {
    if (!activeBurst) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(activeBurst, null, 2));
      setCopiedJson(true);
      setTimeout(() => setCopiedJson(false), 1600);
    } catch (_) {}
  };

  return (
    <div className="stack">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h1>Події</h1>
          <p>
            Відхилення, які система тримала довше за час підтвердження. Закрийте подію, коли знайшли причину: так система вчиться відрізняти справжню несправність від хибної тривоги.
          </p>
        </div>
        <a className="btn btn-sm" href="/api/export.csv" download="techbit_v2_ground_truth.csv">
          <DownloadIcon />
          <span>Завантажити CSV</span>
        </a>
      </div>

      {!hasLiveConnection && (
        <p className="notice" role="note">
          <AlertIcon />
          <span>Блок не підключено. Показано події, збережені раніше. Нові з&apos;являться після підключення порту.</span>
        </p>
      )}

      <section className="panel" aria-labelledby="events-title">
        <h2 id="events-title" className="visually-hidden">Список подій</h2>
        <div className="toolbar">
          <p className="summary num">
            <b>{incidents.length}</b> подій · <b>{openCount}</b> відкриті
            {s3.sdMounted ? (
              <>
                {' '}· на карті пам&apos;яті <b>{fmtInt(s3.sdEvents)}</b>
              </>
            ) : null}
          </p>
          <div className="seg" role="group" aria-label="Фільтр подій">
            <button type="button" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>
              Усі ({incidents.length})
            </button>
            <button type="button" aria-pressed={filter === 'open'} onClick={() => setFilter('open')}>
              Відкриті ({openCount})
            </button>
            <button type="button" aria-pressed={filter === 'closed'} onClick={() => setFilter('closed')}>
              Закриті ({closedCount})
            </button>
          </div>
        </div>

        {filteredIncidents.length === 0 ? (
          <div className="empty">
            <b>{incidents.length === 0 ? 'Подій ще немає' : 'У цьому фільтрі подій немає'}</b>
            <p>
              Подія з&apos;являється, коли колесо тримає відхилення довше за час підтвердження:{' '}
              {cfg.yellowConfirmSec ?? 60} с для жовтого рівня, {cfg.redConfirmSec ?? 5} с для червоного.
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <caption className="visually-hidden">
                Події: час, колесо, причина, рівень, показники й стан
              </caption>
              <thead>
                <tr>
                  <th scope="col">Час, UTC</th>
                  <th scope="col">Колесо</th>
                  <th scope="col">Що сталося</th>
                  <th scope="col">Рівень</th>
                  <th scope="col" className="r">Темп. / Δ Л/П, °C</th>
                  <th scope="col" className="r">Вібрація, мм/с</th>
                  <th scope="col" className="r">Причина за перевіркою</th>
                </tr>
              </thead>
              <tbody>
                {filteredIncidents.map((t) => {
                  const isClosed = t.status === 'CLOSED';
                  const tagSev = severityToTagSev(t.severity);
                  const draft = draftResolutions[t.ticket_id] || '';
                  return (
                    <tr key={t.ticket_id}>
                      <td>
                        <time dateTime={t.created_at_utc}>{fmtUtcDateTime(t.created_at_utc)}</time>
                      </td>
                      <th scope="row" className="mono">{t.wheel_code}</th>
                      <td>
                        {REASON_LABELS[t.reason] || t.reason}
                        {t.reason === 'BASELINE_ZSCORE_DRIFT' && t.z_score ? `, ${fmtUaNum(t.z_score, 1)}σ` : ''}
                      </td>
                      <td>
                        <span className="tag" data-sev={tagSev}>
                          {SEVERITY_LABELS[t.severity] || t.severity}
                        </span>
                      </td>
                      <td className="r">
                        {fmtUaNum(t.temp_c, 1)} / {fmtUaNum(t.temp_delta_c, 1)}
                      </td>
                      <td className="r">{fmtUaNum(t.vib_rms, 2)}</td>
                      <td className="r">
                        {isClosed ? (
                          <span className="tag">
                            {RESOLUTION_LABELS[t.resolution_code] || t.resolution_code || 'Закрито'}
                          </span>
                        ) : (
                          <form className="row-actions" onSubmit={(e) => handleCloseIncident(e, t.ticket_id)}>
                            <label className="visually-hidden" htmlFor={`res-${t.ticket_id}`}>
                              Причина для події {t.wheel_code}
                            </label>
                            <select
                              className="select"
                              id={`res-${t.ticket_id}`}
                              value={draft}
                              onChange={(e) =>
                                setDraftResolutions((prev) => ({
                                  ...prev,
                                  [t.ticket_id]: e.target.value,
                                }))
                              }
                            >
                              <option value="">Вибрати…</option>
                              {RESOLUTION_OPTIONS.map((opt) => (
                                <option key={opt.code} value={opt.code}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                            <button className="btn btn-sm" type="submit" disabled={!draft}>
                              Закрити
                            </button>
                          </form>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {bursts.length > 0 && (
        <details className="disclosure">
          <summary>
            <span>Технічні пакети чорної скриньки (ANOMALY_BURST)</span>
            <span className="small muted num">{bursts.length} шт.</span>
          </summary>
          <div className="disclosure-body stack-sm">
            <div className="inline-row" style={{ flexWrap: 'wrap' }}>
              <select
                className="select"
                aria-label="Вибір пакету ANOMALY_BURST"
                value={String(safeIdx)}
                onChange={(e) => setSelectedIdx(Number(e.target.value) || 0)}
              >
                {bursts.map((b, idx) => (
                  <option key={b.event_id} value={String(idx)}>
                    #{idx + 1} · {b.severity} · {b.wheel_code} · {b.trigger_reason} ({fmtUtcTime(b.timestamp_utc)} UTC)
                  </option>
                ))}
              </select>

              <div className="seg" role="group" aria-label="Режим перегляду пакету">
                <button
                  type="button"
                  aria-pressed={viewerMode === 'json'}
                  onClick={() => setViewerMode('json')}
                >
                  JSON
                </button>
                <button
                  type="button"
                  aria-pressed={viewerMode === 'decoded'}
                  onClick={() => setViewerMode('decoded')}
                >
                  Відліки ({decodedSamples.length})
                </button>
              </div>

              <button type="button" className="btn btn-sm" onClick={handleCopyJson}>
                <IconSwap
                  active={copiedJson}
                  inactiveIcon={<CopyIcon />}
                  activeIcon={<CheckIcon />}
                />
                <span>{copiedJson ? 'Скопійовано' : 'Копіювати'}</span>
              </button>
            </div>

            {viewerMode === 'json' ? (
              <pre className="json-pre">{JSON.stringify(activeBurst, null, 2)}</pre>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Час UTC</th>
                      <th>Вузол</th>
                      <th className="r">T-L / T-R, °C</th>
                      <th className="r">RMS-L / RMS-R, мм/с</th>
                    </tr>
                  </thead>
                  <tbody>
                    {decodedSamples.map((s, idx) => (
                      <tr key={`${s.tsUtc}-${idx}`}>
                        <td className="mono">{fmtUtcTime(s.tsUtc)}</td>
                        <td className="mono">{s.nodeId}</td>
                        <td className="r">
                          {fmtUaNum(s.tL, 1)} / {fmtUaNum(s.tR, 1)}
                        </td>
                        <td className="r">
                          {fmtUaNum(s.vL, 2)} / {fmtUaNum(s.vR, 2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </details>
      )}
    </div>
  );
}
