import React, { useEffect, useRef } from 'react';
import {
  PROFILE_WHEEL_MAP,
  WHEEL_CODES,
  fmtUaNum,
  useWorkbench,
} from '../context/WorkbenchContext';
import { PauseIcon, PlayIcon } from './Icons';

const WHEEL_COLORS_LIGHT = {
  'T1-L': '#2563eb',
  'T1-R': '#e11d48',
  'T2-L': '#0d9488',
  'T2-R': '#d97706',
  'P1-L': '#7c3aed',
  'P1-R': '#16a34a',
  'P2-L': '#4f46e5',
  'P2-R': '#dc2626',
  'P3-L': '#0284c7',
  'P3-R': '#9333ea',
};

const WHEEL_COLORS_DARK = {
  'T1-L': '#60a5fa',
  'T1-R': '#fb7185',
  'T2-L': '#2dd4bf',
  'T2-R': '#fbbf24',
  'P1-L': '#c084fc',
  'P1-R': '#4ade80',
  'P2-L': '#818cf8',
  'P2-R': '#f87171',
  'P3-L': '#38bdf8',
  'P3-R': '#e879f9',
};

function findWheel(state, code) {
  if (!state?.axles) return null;
  for (const ax of state.axles) {
    if (ax.left?.code === code) return { axle: ax, side: ax.left, opposite: ax.right };
    if (ax.right?.code === code) return { axle: ax, side: ax.right, opposite: ax.left };
  }
  return null;
}

function prepareCanvas(canvas) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(260, Math.round(rect.width || 560));
  const h = Math.max(185, Math.round(rect.height || 210));
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h };
}

function readCanvasPalette(isDark) {
  if (isDark) {
    return {
      bg: '#1c2029',
      grid: 'rgba(180, 195, 225, 0.12)',
      text: '#9aa4ba',
      warn: '#eab308',
      crit: '#f87171',
      barLow: '#60a5fa',
      barMid: '#eab308',
      barHigh: '#f87171',
      wheels: WHEEL_COLORS_DARK,
    };
  }
  return {
    bg: '#f8f9fb',
    grid: 'rgba(30, 41, 59, 0.09)',
    text: '#64748b',
    warn: '#b45309',
    crit: '#dc2626',
    barLow: '#2563eb',
    barMid: '#d97706',
    barHigh: '#dc2626',
    wheels: WHEEL_COLORS_LIGHT,
  };
}

export default function LiveCharts({ layout = 'stack' }) {
  const {
    theme,
    state,
    selectedWheel,
    setSelectedWheel,
    chartsFrozen,
    setChartsFrozen,
    historyRef,
    historyTick,
    clearCharts,
  } = useWorkbench();

  const rmsCanvasRef = useRef(null);
  const fftCanvasRef = useRef(null);

  const isDark = theme === 'dark';
  const wheelColors = isDark ? WHEEL_COLORS_DARK : WHEEL_COLORS_LIGHT;

  const profileId = state?.config?.rigProfile || 'mvp_front';
  const visibleWheels = PROFILE_WHEEL_MAP[profileId] || WHEEL_CODES;
  const found = findWheel(state, selectedWheel);
  const axle = found?.axle;
  const side = found?.side;
  const online = Boolean(side?.online);
  const vibWarn = state?.config?.vibWarnRmsMmS ?? 3.5;
  const vibCrit = state?.config?.vibCritRmsMmS ?? 6.5;

  useEffect(() => {
    const pal = readCanvasPalette(isDark);

    const drawAll = () => {
      // 1) Unified All-Wheels RMS Chart
      if (rmsCanvasRef.current) {
        const { ctx, w, h } = prepareCanvas(rmsCanvasRef.current);
        ctx.fillStyle = pal.bg;
        ctx.fillRect(0, 0, w, h);

        const padL = 38;
        const padR = 14;
        const padT = 14;
        const padB = 26;
        const plotW = w - padL - padR;
        const plotH = h - padT - padB;

        let peakVal = vibCrit + 1.2;
        for (const code of visibleWheels) {
          const hist = historyRef.current[code] || [];
          for (const v of hist) {
            if (v !== null && v > peakVal) peakVal = v;
          }
        }
        const yMax = Math.ceil(peakVal);

        ctx.strokeStyle = pal.grid;
        ctx.lineWidth = 1;
        ctx.font = '11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
        ctx.fillStyle = pal.text;

        for (let i = 0; i <= 4; i++) {
          const val = (yMax * i) / 4;
          const y = padT + plotH - (val / yMax) * plotH;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(w - padR, y);
          ctx.stroke();
          ctx.fillText(val.toFixed(1), 4, y + 4);
        }

        const drawThresh = (val, color, label) => {
          const y = padT + plotH - (val / yMax) * plotH;
          if (y < padT || y > padT + plotH) return;
          ctx.save();
          ctx.setLineDash([5, 4]);
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(w - padR, y);
          ctx.stroke();
          ctx.fillStyle = color;
          ctx.fillText(label, w - padR - 38, y - 4);
          ctx.restore();
        };
        drawThresh(vibWarn, pal.warn, 'WARN');
        drawThresh(vibCrit, pal.crit, 'CRIT');

        const plotWheelLine = (code, isSelected) => {
          const arr = historyRef.current[code] || [];
          if (arr.length < 2) return;
          const color = pal.wheels[code] || pal.barLow;
          ctx.save();
          ctx.strokeStyle = color;
          ctx.lineWidth = isSelected ? 2.5 : 1.5;
          ctx.globalAlpha = isSelected ? 1 : 0.72;
          ctx.beginPath();
          let started = false;
          let firstX = padL;
          let lastX = padL;
          for (let i = 0; i < arr.length; i++) {
            const v = arr[i];
            if (v === null) {
              started = false;
              continue;
            }
            const x = padL + (i / Math.max(1, arr.length - 1)) * plotW;
            const y = padT + plotH - (Math.min(v, yMax) / yMax) * plotH;
            if (!started) {
              ctx.moveTo(x, y);
              firstX = x;
              started = true;
            } else {
              ctx.lineTo(x, y);
            }
            lastX = x;
          }
          ctx.stroke();

          if (isSelected && started) {
            ctx.lineTo(lastX, padT + plotH);
            ctx.lineTo(firstX, padT + plotH);
            ctx.closePath();
            ctx.globalAlpha = isDark ? 0.16 : 0.1;
            ctx.fillStyle = color;
            ctx.fill();
          }
          ctx.restore();
        };

        // Draw non-selected wheels first, then selected wheel on top
        for (const code of visibleWheels) {
          if (code !== selectedWheel) plotWheelLine(code, false);
        }
        if (visibleWheels.includes(selectedWheel)) {
          plotWheelLine(selectedWheel, true);
        }

        ctx.fillStyle = pal.text;
        ctx.fillText(
          `Усі колеса (${visibleWheels.length}) · останні 90 відліків, мм/с`,
          padL,
          h - 7
        );
      }

      // 2) 32-Band Fourier FFT Spectrum for Selected Wheel
      if (fftCanvasRef.current && side) {
        const { ctx, w, h } = prepareCanvas(fftCanvasRef.current);
        ctx.fillStyle = pal.bg;
        ctx.fillRect(0, 0, w, h);

        const padL = 36;
        const padR = 14;
        const padT = 14;
        const padB = 26;
        const plotW = w - padL - padR;
        const plotH = h - padT - padB;

        const bins = online && Array.isArray(side.spectrum) ? side.spectrum : new Array(32).fill(0);
        const maxVal = Math.max(40, ...bins);

        ctx.strokeStyle = pal.grid;
        ctx.lineWidth = 1;
        ctx.font = '11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
        ctx.fillStyle = pal.text;

        for (let i = 0; i <= 4; i++) {
          const y = padT + (plotH * i) / 4;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(w - padR, y);
          ctx.stroke();
          ctx.fillText(String(Math.round(maxVal * (1 - i / 4))), 4, y + 4);
        }

        const barStep = plotW / 32;
        const barW = Math.max(3, barStep - 3);
        for (let b = 0; b < 32; b++) {
          const mag = Number(bins[b] || 0);
          const bh = (mag / maxVal) * plotH;
          const x = padL + b * barStep + 1.5;
          const y = padT + plotH - bh;
          const fCenter = b * 140 + 70;
          ctx.fillStyle = fCenter < 600 ? pal.barLow : fCenter < 2400 ? pal.barMid : pal.barHigh;
          ctx.fillRect(x, y, barW, Math.max(1, bh));
        }

        ctx.fillStyle = pal.text;
        [0, 700, 1400, 2100, 2800, 3500, 4480].forEach((hz) => {
          const x = padL + (hz / 4480) * plotW;
          ctx.fillText(`${hz}`, Math.min(w - 32, Math.max(padL, x - 12)), h - 7);
        });
      }
    };

    drawAll();
    window.addEventListener('resize', drawAll);
    return () => window.removeEventListener('resize', drawAll);
  }, [isDark, historyTick, selectedWheel, visibleWheels, side, online, vibWarn, vibCrit, historyRef]);

  return (
    <section className="panel" aria-labelledby="charts-title">
      <div className="panel-head">
        <h2 id="charts-title">Графіки вібрації та спектр Фур&apos;є</h2>
        <div className="inline-row">
          <button
            type="button"
            className="btn btn-sm"
            aria-pressed={chartsFrozen}
            onClick={() => setChartsFrozen((f) => !f)}
          >
            {chartsFrozen ? <PlayIcon /> : <PauseIcon />}
            <span>{chartsFrozen ? 'Продовжити' : 'Пауза'}</span>
          </button>
          <button type="button" className="btn btn-sm btn-quiet" onClick={clearCharts}>
            Очистити
          </button>
        </div>
      </div>

      <div className="panel-body">
        <div className="chart-toolbar">
          <div className="wheel-legend" role="group" aria-label="Колеса на графіку та вибір для Фур'є">
            {visibleWheels.map((code) => {
              const wInfo = findWheel(state, code);
              const wOnline = Boolean(wInfo?.side?.online);
              const val = wOnline ? fmtUaNum(wInfo.side.rmsMmS, 2) : '—';
              return (
                <button
                  key={code}
                  type="button"
                  className="legend-pill"
                  aria-pressed={selectedWheel === code}
                  onClick={() => setSelectedWheel(code)}
                >
                  <span
                    className="legend-dot"
                    style={{ background: wheelColors[code] || '#2563eb' }}
                    aria-hidden="true"
                  />
                  <span className="mono">{code}</span>
                  <span className="muted">{val}</span>
                </button>
              );
            })}
          </div>

          <span className="small muted num">
            Фокус: <strong className="mono">{selectedWheel}</strong> ·{' '}
            {online
              ? `${fmtUaNum(side.tempC, 1)} °C · Δ${fmtUaNum(axle?.tempDeltaC, 1)}° · Kurt ${fmtUaNum(side.kurtosis, 1)} · fDom ${Math.round(side.fDomHz || 0)} Гц`
              : 'немає зв’язку'}
          </span>
        </div>

        <div className="chart-grid" data-layout={layout}>
          <div className="chart-box">
            <div className="chart-box-head">
              <h3>Усі колеса · вібрація RMS (мм/с)</h3>
              <span className="small muted num">
                Поріг: {fmtUaNum(vibWarn, 1)} / {fmtUaNum(vibCrit, 1)} мм/с
              </span>
            </div>
            <canvas ref={rmsCanvasRef} width={580} height={210} aria-label="Спільний графік RMS вібрації всіх коліс" />
          </div>

          <div className="chart-box">
            <div className="chart-box-head">
              <h3>Спектр Фур&apos;є (FFT · {selectedWheel})</h3>
              <span className="small muted">0–600 дорога · 600–2400 підшипник · 2400–4480 гальма</span>
            </div>
            <canvas ref={fftCanvasRef} width={580} height={210} aria-label="Графік спектру Фур'є FFT" />
          </div>
        </div>
      </div>
    </section>
  );
}
