'use client';

import { useState } from 'react';
import type { Locale } from '@/lib/site-config';

type ScenarioId = 'asymmetry' | 'normal' | 'downhill' | 'linkloss';

interface WheelReading {
  temp: string;
  state: 'ok' | 'warm' | 'alert' | 'offline';
}

interface ScenarioConfig {
  id: ScenarioId;
  tabUk: string;
  tabEn: string;
  badgeUk: string;
  badgeEn: string;
  screenLine1Uk: string;
  screenLine1En: string;
  screenLine2Uk: string;
  screenLine2En: string;
  summaryUk: string;
  summaryEn: string;
  statusColor: string;
  buzzerActive: boolean;
  linkHealthy: boolean;
  wheels: {
    t1L: WheelReading;
    t1R: WheelReading;
    t2L: WheelReading;
    t2R: WheelReading;
    tr1L: WheelReading;
    tr1R: WheelReading;
    tr2L: WheelReading;
    tr2R: WheelReading;
  };
}

const SCENARIOS: readonly ScenarioConfig[] = [
  {
    id: 'asymmetry',
    tabUk: 'Підклинив супорт (тривога)',
    tabEn: 'Sticking caliper (alert)',
    badgeUk: 'ТРИВОГА • П2-ПР',
    badgeEn: 'ALERT • TR2-R',
    screenLine1Uk: 'ПРИЧІП • ПАРА 2 ПР',
    screenLine1En: 'TRAILER • PAIR 2 R',
    screenLine2Uk: '148 °C  (Δ +86 °C)',
    screenLine2En: '148 °C  (Δ +86 °C)',
    summaryUk:
      'Праве колесо задньої робочої осі напівпричепа нагрівається на 86 °C швидше за ліве парне колесо, а вібрація зростає. Блок 3.5" у кабіні вмикає звуковий сигнал і показує точну позицію колеса, а диспетчер отримує сповіщення з координатами.',
    summaryEn:
      'The right rear working wheel on the semi-trailer runs 86 °C hotter than its left axle mate while vibration rises. The 3.5" cab display triggers the buzzer with the exact wheel position and alerts the dispatcher with GNSS coordinates.',
    statusColor: '#EF4444',
    buzzerActive: true,
    linkHealthy: true,
    wheels: {
      t1L: { temp: '46°C', state: 'ok' },
      t1R: { temp: '48°C', state: 'ok' },
      t2L: { temp: '54°C', state: 'ok' },
      t2R: { temp: '55°C', state: 'ok' },
      tr1L: { temp: '58°C', state: 'ok' },
      tr1R: { temp: '60°C', state: 'ok' },
      tr2L: { temp: '62°C', state: 'ok' },
      tr2R: { temp: '148°C', state: 'alert' },
    },
  },
  {
    id: 'downhill',
    tabUk: 'Затяжний спуск (без хибної тривоги)',
    tabEn: 'Long descent (no false alarm)',
    badgeUk: 'СИМЕТРИЧНИЙ НАГРІВ',
    badgeEn: 'SYMMETRIC HEAT',
    screenLine1Uk: 'СПУСК • ВСІ ОСІ',
    screenLine1En: 'DESCENT • BALANCED',
    screenLine2Uk: '116 / 119 °C (Δ 3°)',
    screenLine2En: '116 / 119 °C (Δ 3°)',
    summaryUk:
      'На гірському спуску гальма нагріваються рівномірно з обох боків осі (різниця в межах 2–4 °C). Алгоритм парного порівняння бачить симетрію і не відволікає водія хибними тривогами.',
    summaryEn:
      'On a mountain descent both wheels on every axle heat up together within 2–4 °C. Axle-pair differential comparison recognizes symmetric braking load and avoids nuisance false alarms.',
    statusColor: '#F59E0B',
    buzzerActive: false,
    linkHealthy: true,
    wheels: {
      t1L: { temp: '94°C', state: 'warm' },
      t1R: { temp: '96°C', state: 'warm' },
      t2L: { temp: '108°C', state: 'warm' },
      t2R: { temp: '110°C', state: 'warm' },
      tr1L: { temp: '114°C', state: 'warm' },
      tr1R: { temp: '117°C', state: 'warm' },
      tr2L: { temp: '116°C', state: 'warm' },
      tr2R: { temp: '119°C', state: 'warm' },
    },
  },
  {
    id: 'normal',
    tabUk: 'Штатний рух',
    tabEn: 'Normal cruise',
    badgeUk: 'НОРМА • 8 КОЛІС',
    badgeEn: 'NORMAL • 8 WHEELS',
    screenLine1Uk: 'ВСІ 4 ПАРИ В НОРМІ',
    screenLine1En: 'ALL 4 PAIRS NORMAL',
    screenLine2Uk: '44–54 °C  •  Δ ≤ 2°',
    screenLine2En: '44–54 °C  •  Δ ≤ 2°',
    summaryUk:
      'Усі 4 колеса тягача та 4 робочі колеса напівпричепа працюють у штатному діапазоні. На 3.5" екрані в кабіні відображається спокійний статус без нав’язливих сигналів.',
    summaryEn:
      'All 4 tractor wheels and 4 working semi-trailer wheels are balanced within normal temperatures. The 3.5" cab screen stays calm and legible without distracting the driver.',
    statusColor: '#10B981',
    buzzerActive: false,
    linkHealthy: true,
    wheels: {
      t1L: { temp: '44°C', state: 'ok' },
      t1R: { temp: '45°C', state: 'ok' },
      t2L: { temp: '51°C', state: 'ok' },
      t2R: { temp: '52°C', state: 'ok' },
      tr1L: { temp: '50°C', state: 'ok' },
      tr1R: { temp: '52°C', state: 'ok' },
      tr2L: { temp: '53°C', state: 'ok' },
      tr2R: { temp: '54°C', state: 'ok' },
    },
  },
  {
    id: 'linkloss',
    tabUk: 'Перечеплення / втрата зв’язку',
    tabEn: 'Trailer swap / link loss',
    badgeUk: 'НЕМАЄ ЗВ’ЯЗКУ ПРИЧЕПА',
    badgeEn: 'TRAILER LINK LOST',
    screenLine1Uk: 'ПРИЧІП: ПОШУК МОДУЛЯ',
    screenLine1En: 'TRAILER: LINK CHECK',
    screenLine2Uk: 'ТЯГАЧ OK • ПРИЧІП —',
    screenLine2En: 'TRACTOR OK • TRL —',
    summaryUk:
      'Система відрізняє відсутність зв’язку або обрив датчика від «нормального» стану. Після підчеплення іншого оснащеного напівпричепа зв’язок відновлюється автоматично без ручного налаштування.',
    summaryEn:
      'WheelGuard explicitly flags a disconnected trailer module or damaged sensor cable instead of showing false green. Coupling to another equipped semi-trailer pairs automatically with zero manual setup.',
    statusColor: '#38BDF8',
    buzzerActive: false,
    linkHealthy: false,
    wheels: {
      t1L: { temp: '45°C', state: 'ok' },
      t1R: { temp: '46°C', state: 'ok' },
      t2L: { temp: '51°C', state: 'ok' },
      t2R: { temp: '52°C', state: 'ok' },
      tr1L: { temp: '—', state: 'offline' },
      tr1R: { temp: '—', state: 'offline' },
      tr2L: { temp: '—', state: 'offline' },
      tr2R: { temp: '—', state: 'offline' },
    },
  },
];

function pillColors(state: WheelReading['state']) {
  switch (state) {
    case 'alert':
      return { fill: '#450A0A', stroke: '#EF4444', text: '#FECACA', dot: '#EF4444' };
    case 'warm':
      return { fill: '#451A03', stroke: '#F59E0B', text: '#FDE68A', dot: '#F59E0B' };
    case 'offline':
      return { fill: '#0F172A', stroke: '#64748B', text: '#94A3B8', dot: '#64748B' };
    default:
      return { fill: '#052E1E', stroke: '#10B981', text: '#A7F3D0', dot: '#10B981' };
  }
}

function sensorDotFill(state: WheelReading['state']) {
  if (state === 'alert') return '#EF4444';
  if (state === 'offline') return '#64748B';
  return '#FB923C';
}

export function WheelGuardSchematic({ locale }: { locale: Locale }) {
  const [activeId, setActiveId] = useState<ScenarioId>('asymmetry');
  const scenario = SCENARIOS.find((s) => s.id === activeId) ?? SCENARIOS[0];
  const isUk = locale === 'uk';

  const wheelNodes: Array<{
    key: keyof ScenarioConfig['wheels'];
    cx: number;
    side: 'top' | 'bottom';
  }> = [
    { key: 't1L', cx: 308, side: 'top' },
    { key: 't1R', cx: 308, side: 'bottom' },
    { key: 't2L', cx: 472, side: 'top' },
    { key: 't2R', cx: 472, side: 'bottom' },
    { key: 'tr1L', cx: 720, side: 'top' },
    { key: 'tr1R', cx: 720, side: 'bottom' },
    { key: 'tr2L', cx: 968, side: 'top' },
    { key: 'tr2R', cx: 968, side: 'bottom' },
  ];

  return (
    <div className="surface-obsidian rounded-[20px] p-3 text-white sm:p-4">
      {/* Header + Interactive Scenario Switcher (concentric rounded-xl shell -> 4-col balanced row on desktop) */}
      <div className="flex flex-col gap-3 border-b border-white/10 pb-3.5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#FB923C]">
            {isUk ? 'Архітектурна схема WheelGuard • Тягач + напівпричіп' : 'WheelGuard System Schematic • Tractor + Semi-Trailer'}
          </p>
          <p className="mt-0.5 text-sm text-slate-300">
            {isUk
              ? 'Оберіть дорожній сценарій, щоб побачити реакцію системи на 8 контрольованих колесах:'
              : 'Switch road scenarios to inspect how the 8 monitored wheels and 3.5" cab unit respond:'}
          </p>
        </div>

        <div
          role="tablist"
          aria-label={isUk ? 'Сценарії роботи WheelGuard' : 'WheelGuard operating scenarios'}
          className="grid grid-cols-1 gap-1 rounded-xl bg-white/[0.06] p-1 ring-1 ring-white/10 sm:grid-cols-2 lg:grid-cols-4"
        >
          {SCENARIOS.map((item) => {
            const active = item.id === activeId;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setActiveId(item.id)}
                className={`pressable min-h-10 rounded-lg px-3 py-2 text-center text-xs font-semibold ${
                  active
                    ? 'bg-[#EA580C] text-white shadow-sm'
                    : 'text-slate-300 hover:bg-white/10 hover:text-white'
                }`}
              >
                {isUk ? item.tabUk : item.tabEn}
              </button>
            );
          })}
        </div>
      </div>

      {/* Clean full-width engineering SVG diagram — mathematically spaced bands, zero text overlap */}
      <div className="mt-3 overflow-x-auto rounded-xl bg-[#0B1016] p-2 ring-1 ring-white/10 sm:p-3">
        <svg
          viewBox="0 0 1120 448"
          className="h-auto w-full min-w-[760px]"
          role="img"
          aria-label={
            isUk
              ? 'Архітектурна схема WheelGuard: 3.5-дюймовий блок у кабіні, 1 рамний модуль на 4 колеса тягача, бездротовий канал і 1 рамний модуль на 4 робочі колеса напівпричепа з позначеною підйомною віссю.'
              : 'WheelGuard architectural schematic: 3.5-inch cab display unit, 1 frame module for 4 tractor wheels, wireless tractor-trailer bridge, and 1 frame module for 4 working semi-trailer wheels plus unmonitored lift axle.'
          }
        >
          <defs>
            <pattern id="wg-grid" width="28" height="28" patternUnits="userSpaceOnUse">
              <path d="M 28 0 L 0 0 0 28" fill="none" stroke="rgba(148,163,184,0.06)" strokeWidth="1" />
            </pattern>
          </defs>

          <rect x="0" y="0" width="1120" height="448" rx="10" fill="#0B1016" />
          <rect x="0" y="0" width="1120" height="448" rx="10" fill="url(#wg-grid)" />

          {/* ================= TOP ZONE HEADERS (y=14..64) ================= */}
          {/* Zone 1: Cab */}
          <rect x="16" y="14" width="208" height="48" rx="8" fill="#111924" stroke="rgba(255,255,255,0.12)" />
          <text x="28" y="34" fill="#F8FAFC" fontSize="13" fontWeight="600">
            {isUk ? '1. Кабіна водія' : '1. Driver Cab'}
          </text>
          <text x="28" y="51" fill="#94A3B8" fontSize="11">
            {isUk ? 'Блок 3.5" • USB 5 В • 1 SIM' : '3.5" Unit • USB 5V • 1 SIM'}
          </text>

          {/* Zone 2: Tractor */}
          <rect x="242" y="14" width="302" height="48" rx="8" fill="#111924" stroke="rgba(56,189,248,0.28)" />
          <text x="254" y="34" fill="#F8FAFC" fontSize="13" fontWeight="600">
            {isUk ? '2. Тягач — 1 рамний модуль' : '2. Tractor — 1 Frame Module'}
          </text>
          <text x="254" y="51" fill="#93C5FD" fontSize="11">
            {isUk ? '4 колеса (2 пари) • 4 дроти до ступиць' : '4 wheels (2 pairs) • 4 hub cables'}
          </text>

          {/* Zone 3: Semi-trailer */}
          <rect x="594" y="14" width="510" height="48" rx="8" fill="#111924" stroke="rgba(56,189,248,0.28)" />
          <text x="606" y="34" fill="#F8FAFC" fontSize="13" fontWeight="600">
            {isUk ? '3. Напівпричіп — 1 рамний модуль' : '3. Semi-Trailer — 1 Frame Module'}
          </text>
          <text x="606" y="51" fill="#93C5FD" fontSize="11">
            {isUk
              ? '4 робочі колеса (2 пари) + середня підйомна вісь без датчиків • 24 В від причепа'
              : '4 working wheels (2 pairs) + unmonitored middle lift axle • 24V trailer power'}
          </text>

          {/* ================= WIRELESS LINK BAND (y=74..112, open air) ================= */}
          {/* Cab <-> Tractor wireless link */}
          <path
            d="M 120 144 L 120 88 L 390 88 L 390 212"
            fill="none"
            stroke="#38BDF8"
            strokeWidth="1.75"
            strokeDasharray="5 5"
            opacity="0.72"
          />
          {/* Tractor <-> Trailer wireless link */}
          <path
            d="M 390 88 L 650 88 L 650 212"
            fill="none"
            stroke={scenario.linkHealthy ? '#38BDF8' : '#EF4444'}
            strokeWidth="2"
            strokeDasharray={scenario.linkHealthy ? '6 5' : '3 5'}
            opacity="0.9"
          />
          {/* Wireless link pill cleanly placed in open air above fifth-wheel hitch */}
          <rect
            x="490"
            y="74"
            width="160"
            height="26"
            rx="13"
            fill={scenario.linkHealthy ? '#0C2538' : '#3B0F15'}
            stroke={scenario.linkHealthy ? '#38BDF8' : '#EF4444'}
            strokeWidth="1.2"
          />
          <text
            x="570"
            y="91"
            textAnchor="middle"
            fill={scenario.linkHealthy ? '#BAE6FD' : '#FECACA'}
            fontSize="11"
            fontWeight="600"
          >
            {scenario.linkHealthy
              ? isUk
                ? 'Бездротове авто-з’єднання'
                : 'Auto wireless trailer link'
              : isUk
                ? 'Розрив зв’язку причепа'
                : 'Trailer wireless link lost'}
          </text>

          {/* ================= CAB UNIT (x=16..224, y=144..326) ================= */}
          <rect x="16" y="144" width="208" height="182" rx="14" fill="#121A24" stroke="rgba(255,255,255,0.16)" strokeWidth="1.4" />
          {/* 3.5" screen frame */}
          <rect x="28" y="158" width="144" height="96" rx="8" fill="#070B10" stroke={scenario.statusColor} strokeWidth="1.8" />
          {/* Top screen status pill */}
          <rect x="36" y="166" width="128" height="20" rx="4" fill={scenario.statusColor} opacity="0.22" />
          <text x="100" y="180" textAnchor="middle" fill="#FFFFFF" fontSize="10" fontWeight="600">
            {isUk ? scenario.badgeUk : scenario.badgeEn}
          </text>
          {/* Screen main lines */}
          <text x="100" y="206" textAnchor="middle" fill="#CBD5E1" fontSize="10" fontWeight="600">
            {isUk ? scenario.screenLine1Uk : scenario.screenLine1En}
          </text>
          <text x="100" y="229" textAnchor="middle" fill="#FFFFFF" fontSize="13.5" fontWeight="600">
            {isUk ? scenario.screenLine2Uk : scenario.screenLine2En}
          </text>
          <text x="100" y="245" textAnchor="middle" fill="#94A3B8" fontSize="9.5">
            {isUk ? '3.5" екран у кабіні' : '3.5" cab display'}
          </text>

          {/* Rotary knob + single button + buzzer */}
          <circle cx="196" cy="184" r="14" fill="#1E293B" stroke="#94A3B8" strokeWidth="1.5" />
          <line x1="196" y1="184" x2="203" y2="177" stroke="#F8FAFC" strokeWidth="2" strokeLinecap="round" />
          <rect x="186" y="210" width="20" height="14" rx="4" fill="#1E293B" stroke="#94A3B8" strokeWidth="1.2" />
          <circle cx="196" cy="242" r="5" fill={scenario.buzzerActive ? '#EF4444' : '#334155'} />
          {scenario.buzzerActive && (
            <circle cx="196" cy="242" r="10" fill="none" stroke="#EF4444" strokeWidth="1.5" strokeDasharray="3 2" />
          )}

          {/* Cab hardware footnotes */}
          <rect x="28" y="266" width="184" height="48" rx="8" fill="#0B1119" stroke="rgba(255,255,255,0.08)" />
          <text x="38" y="285" fill="#E2E8F0" fontSize="10.5" fontWeight="600">
            {isUk ? 'Енкодер + кнопка + зумер' : 'Rotary knob + button + buzzer'}
          </text>
          <text x="38" y="303" fill="#94A3B8" fontSize="10.5">
            {isUk ? 'USB 5 В • 1 SIM + GNSS диспетчеру' : 'USB 5V • 1 SIM + GNSS dispatch'}
          </text>

          {/* ================= TRACTOR CHASSIS (x=248..540, y=184..284) ================= */}
          <rect x="248" y="186" width="292" height="96" rx="10" fill="#131C27" stroke="#334155" strokeWidth="1.5" />
          {/* Steel frame rails */}
          <line x1="258" y1="202" x2="530" y2="202" stroke="#475569" strokeWidth="3" />
          <line x1="258" y1="266" x2="530" y2="266" stroke="#475569" strokeWidth="3" />

          {/* Tractor Axle Shafts */}
          <line x1="308" y1="176" x2="308" y2="292" stroke="#64748B" strokeWidth="5" />
          <line x1="472" y1="176" x2="472" y2="292" stroke="#64748B" strokeWidth="6" />

          {/* 4 Orange Sensor Cables to Tractor Module (x=350..430, y=212..256) */}
          <path d="M 308 184 L 330 184 L 330 225 L 350 225" fill="none" stroke="#FB923C" strokeWidth="2.2" />
          <path d="M 308 284 L 330 284 L 330 243 L 350 243" fill="none" stroke="#FB923C" strokeWidth="2.2" />
          <path d="M 472 184 L 450 184 L 450 225 L 430 225" fill="none" stroke="#FB923C" strokeWidth="2.2" />
          <path d="M 472 284 L 450 284 L 450 243 L 430 243" fill="none" stroke="#FB923C" strokeWidth="2.2" />

          {/* Tractor Frame Module Box */}
          <rect x="350" y="212" width="80" height="44" rx="7" fill="#1D4ED8" stroke="#93C5FD" strokeWidth="1.5" />
          <text x="390" y="232" textAnchor="middle" fill="#FFFFFF" fontSize="11" fontWeight="600">
            {isUk ? 'МОДУЛЬ 1' : 'MODULE 1'}
          </text>
          <text x="390" y="247" textAnchor="middle" fill="#DBEAFE" fontSize="9.5">
            {isUk ? '4 колеса • 24В' : '4 wheels • 24V'}
          </text>

          {/* ================= FIFTH-WHEEL COUPLER GAP (x=544..590) ================= */}
          <rect x="546" y="218" width="42" height="32" rx="6" fill="#0F172A" stroke="#475569" strokeDasharray="3 3" />
          <text x="567" y="238" textAnchor="middle" fill="#94A3B8" fontSize="10" fontWeight="600">
            {isUk ? 'Сідло' : 'Hitch'}
          </text>

          {/* ================= TRAILER CHASSIS (x=594..1096, y=184..284) ================= */}
          <rect
            x="594"
            y="186"
            width="502"
            height="96"
            rx="10"
            fill="#131C27"
            stroke={scenario.linkHealthy ? '#334155' : '#64748B'}
            strokeWidth="1.5"
            opacity={scenario.linkHealthy ? 1 : 0.72}
          />
          {/* Steel frame rails */}
          <line x1="606" y1="202" x2="1084" y2="202" stroke="#475569" strokeWidth="3" />
          <line x1="606" y1="266" x2="1084" y2="266" stroke="#475569" strokeWidth="3" />

          {/* Trailer Axle 1 (Monitored) */}
          <line x1="720" y1="176" x2="720" y2="292" stroke="#64748B" strokeWidth="6" />
          {/* Trailer Axle 2 (Middle Lift Axle — clearly dashed / unmonitored) */}
          <line x1="844" y1="176" x2="844" y2="292" stroke="#475569" strokeWidth="4" strokeDasharray="6 5" />
          {/* Trailer Axle 3 (Monitored) */}
          <line x1="968" y1="176" x2="968" y2="292" stroke="#64748B" strokeWidth="6" />

          {/* Lift Axle Tires (muted dashed silhouette) */}
          <rect x="818" y="156" width="52" height="22" rx="5" fill="#111827" stroke="#475569" strokeDasharray="4 3" />
          <rect x="818" y="290" width="52" height="22" rx="5" fill="#111827" stroke="#475569" strokeDasharray="4 3" />
          <rect x="798" y="122" width="92" height="24" rx="6" fill="#111827" stroke="#334155" strokeDasharray="3 3" />
          <text x="844" y="138" textAnchor="middle" fill="#94A3B8" fontSize="10.5">
            {isUk ? 'Підйомна вісь' : 'Lift axle'}
          </text>
          <text x="844" y="334" textAnchor="middle" fill="#64748B" fontSize="10">
            {isUk ? 'без датчиків' : 'unmonitored'}
          </text>

          {/* 4 Orange Sensor Cables from Trailer Module (x=610..690, y=212..256) to Axle 1 & Axle 3 */}
          <g opacity={scenario.linkHealthy ? 1 : 0.4}>
            <path d="M 690 223 L 705 223 L 705 184 L 720 184" fill="none" stroke="#FB923C" strokeWidth="2.2" />
            <path d="M 690 245 L 705 245 L 705 284 L 720 284" fill="none" stroke="#FB923C" strokeWidth="2.2" />
            <path d="M 690 216 L 948 216 L 948 184 L 968 184" fill="none" stroke="#FB923C" strokeWidth="2.2" />
            <path
              d="M 690 252 L 948 252 L 948 284 L 968 284"
              fill="none"
              stroke={scenario.wheels.tr2R.state === 'alert' ? '#EF4444' : '#FB923C'}
              strokeWidth={scenario.wheels.tr2R.state === 'alert' ? '2.8' : '2.2'}
            />
          </g>

          {/* Trailer Frame Module Box */}
          <rect
            x="610"
            y="212"
            width="80"
            height="44"
            rx="7"
            fill={scenario.linkHealthy ? '#1D4ED8' : '#334155'}
            stroke={scenario.linkHealthy ? '#93C5FD' : '#94A3B8'}
            strokeWidth="1.5"
          />
          <text x="650" y="232" textAnchor="middle" fill="#FFFFFF" fontSize="11" fontWeight="600">
            {isUk ? 'МОДУЛЬ 2' : 'MODULE 2'}
          </text>
          <text x="650" y="247" textAnchor="middle" fill="#DBEAFE" fontSize="9.5">
            {isUk ? '4 колеса • 24В' : '4 wheels • 24V'}
          </text>

          {/* ================= 8 MONITORED TIRES, HUB SENSORS & TEMP PILLS ================= */}
          {wheelNodes.map((node) => {
            const reading = scenario.wheels[node.key];
            const colors = pillColors(reading.state);
            const tireY = node.side === 'top' ? 156 : 290;
            const sensorY = node.side === 'top' ? 184 : 284;
            const pillY = node.side === 'top' ? 122 : 318;
            const isAlert = reading.state === 'alert';

            return (
              <g key={node.key}>
                {/* Tire */}
                <rect
                  x={node.cx - 28}
                  y={tireY}
                  width="56"
                  height="22"
                  rx="6"
                  fill={isAlert ? '#450A0A' : '#1E293B'}
                  stroke={isAlert ? '#EF4444' : '#94A3B8'}
                  strokeWidth={isAlert ? '2' : '1.4'}
                />
                {/* Hub sensor glow point */}
                {isAlert && <circle cx={node.cx} cy={sensorY} r="9" fill="#EF4444" opacity="0.32" />}
                <circle cx={node.cx} cy={sensorY} r="4.5" fill={sensorDotFill(reading.state)} stroke="#0B1016" strokeWidth="1.4" />
                {/* Temperature readout pill cleanly outside tire silhouette */}
                <rect
                  x={node.cx - 40}
                  y={pillY}
                  width="80"
                  height="24"
                  rx="6"
                  fill={colors.fill}
                  stroke={colors.stroke}
                  strokeWidth={isAlert ? '1.8' : '1.2'}
                />
                <circle cx={node.cx - 26} cy={pillY + 12} r="3.2" fill={colors.dot} />
                <text
                  x={node.cx + 5}
                  y={pillY + 16}
                  textAnchor="middle"
                  fill={colors.text}
                  fontSize="11.5"
                  fontWeight="600"
                >
                  {reading.temp}
                </text>
              </g>
            );
          })}

          {/* ================= AXLE PAIR TAGS (y=364) ================= */}
          <text x="308" y="366" textAnchor="middle" fill="#94A3B8" fontSize="11" fontWeight="600">
            {isUk ? 'Тягач • Пара 1' : 'Tractor • Pair 1'}
          </text>
          <text x="472" y="366" textAnchor="middle" fill="#94A3B8" fontSize="11" fontWeight="600">
            {isUk ? 'Тягач • Пара 2' : 'Tractor • Pair 2'}
          </text>
          <text x="720" y="366" textAnchor="middle" fill="#94A3B8" fontSize="11" fontWeight="600">
            {isUk ? 'Причіп • Пара 1' : 'Trailer • Pair 1'}
          </text>
          <text x="968" y="366" textAnchor="middle" fill="#94A3B8" fontSize="11" fontWeight="600">
            {isUk ? 'Причіп • Пара 2' : 'Trailer • Pair 2'}
          </text>

          {/* ================= BOTTOM LEGEND STRIP (y=390..434) ================= */}
          <line x1="16" y1="388" x2="1104" y2="388" stroke="rgba(255,255,255,0.09)" />

          <g transform="translate(24, 408)">
            <circle cx="6" cy="4" r="5" fill="#FB923C" />
            <text x="18" y="8" fill="#CBD5E1" fontSize="11.5">
              {isUk ? 'Датчик на ступиці (T° + вібрація)' : 'Hub-end sensor (temp + vibration)'}
            </text>
          </g>
          <g transform="translate(310, 408)">
            <rect x="0" y="-2" width="14" height="12" rx="3" fill="#1D4ED8" stroke="#93C5FD" />
            <text x="22" y="8" fill="#CBD5E1" fontSize="11.5">
              {isUk ? '1 рамний модуль = 4 колеса' : '1 frame module = 4 wheels'}
            </text>
          </g>
          <g transform="translate(565, 408)">
            <line x1="0" y1="4" x2="20" y2="4" stroke="#38BDF8" strokeWidth="2" strokeDasharray="4 3" />
            <text x="28" y="8" fill="#CBD5E1" fontSize="11.5">
              {isUk ? 'Бездротовий канал без роз’єму в кабіну' : 'Wireless link — no extra trailer plug'}
            </text>
          </g>
          <g transform="translate(888, 408)">
            <circle cx="6" cy="4" r="5" fill="#EF4444" />
            <text x="18" y="8" fill="#FECACA" fontSize="11.5" fontWeight="600">
              {isUk ? 'Асиметрія пари = тривога' : 'Axle asymmetry = alert'}
            </text>
          </g>
        </svg>
      </div>

      {/* Semantic HTML explanation below schematic (accessible + crawlable without JS) */}
      <div className="mt-3 flex flex-col gap-3 rounded-xl bg-white/[0.04] px-4 py-3.5 ring-1 ring-white/10 sm:flex-row sm:items-start sm:justify-between">
        <div className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#FB923C]">
            {isUk ? scenario.tabUk : scenario.tabEn}
          </p>
          <p className="mt-1 text-sm leading-relaxed text-slate-200">
            {isUk ? scenario.summaryUk : scenario.summaryEn}
          </p>
        </div>
        <dl className="grid shrink-0 grid-cols-2 gap-x-5 gap-y-1 border-t border-white/10 pt-2.5 text-xs sm:border-l sm:border-t-0 sm:pl-5 sm:pt-0">
          <div>
            <dt className="text-slate-400">{isUk ? 'Модулів на автопоїзд' : 'Modules per rig'}</dt>
            <dd className="tabular-nums font-semibold text-white">2 (4 + 4)</dd>
          </div>
          <div>
            <dt className="text-slate-400">{isUk ? 'SIM-карток' : 'SIM cards'}</dt>
            <dd className="tabular-nums font-semibold text-white">1 ({isUk ? 'у кабіні' : 'in cab'})</dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
