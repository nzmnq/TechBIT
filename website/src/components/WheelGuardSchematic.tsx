'use client';

import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import type { Locale } from '@/lib/site-config';

/*
 * Plan view of the rig, drawn top-down the way a mechanic reads axle positions:
 * cab at the top, tractor axles, fifth wheel, trailer axles. Plain HTML, so the
 * temperatures stay real text at every width and the layout never scrolls sideways.
 * Colour only marks wheel state: normal is uncoloured, warm is amber, alert is red,
 * no data is slate.
 */

type ScenarioId = 'normal' | 'downhill' | 'asymmetry' | 'linkloss';
type WheelState = 'ok' | 'warm' | 'alert' | 'offline';
type WheelKey = 't1L' | 't1R' | 't2L' | 't2R' | 'tr1L' | 'tr1R' | 'tr2L' | 'tr2R';
type Tone = 'neutral' | 'warm' | 'alert' | 'offline';
type Copy = { uk: string; en: string };

interface WheelReading {
  temp: number | null;
  state: WheelState;
}

interface ScenarioConfig {
  id: ScenarioId;
  tab: Copy;
  screenBadge: Copy;
  screenLine1: Copy;
  screenLine2: string;
  summary: Copy;
  tone: Tone;
  buzzerActive: boolean;
  linkHealthy: boolean;
  wheels: Record<WheelKey, WheelReading>;
}

/* Story order: calm first, then the case that must not alarm, then the real alarm. */
const SCENARIOS: readonly ScenarioConfig[] = [
  {
    id: 'normal',
    tab: { uk: 'Штатний рух', en: 'Normal cruise' },
    screenBadge: { uk: 'НОРМА • 8 КОЛІС', en: 'NORMAL • 8 WHEELS' },
    screenLine1: { uk: 'ВСІ 4 ПАРИ В НОРМІ', en: 'ALL 4 PAIRS NORMAL' },
    screenLine2: '44–54 °C  •  Δ ≤ 2°',
    summary: {
      uk: 'Усі 4 колеса тягача та 4 робочі колеса напівпричепа працюють у штатному діапазоні. На 3.5" екрані в кабіні відображається спокійний статус без нав’язливих сигналів.',
      en: 'All 4 tractor wheels and 4 working semi-trailer wheels are balanced within normal temperatures. The 3.5" cab screen stays calm and legible without distracting the driver.',
    },
    tone: 'neutral',
    buzzerActive: false,
    linkHealthy: true,
    wheels: {
      t1L: { temp: 44, state: 'ok' },
      t1R: { temp: 45, state: 'ok' },
      t2L: { temp: 51, state: 'ok' },
      t2R: { temp: 52, state: 'ok' },
      tr1L: { temp: 50, state: 'ok' },
      tr1R: { temp: 52, state: 'ok' },
      tr2L: { temp: 53, state: 'ok' },
      tr2R: { temp: 54, state: 'ok' },
    },
  },
  {
    id: 'downhill',
    tab: { uk: 'Затяжний спуск', en: 'Long descent' },
    screenBadge: { uk: 'СИМЕТРИЧНИЙ НАГРІВ', en: 'SYMMETRIC HEAT' },
    screenLine1: { uk: 'СПУСК • ВСІ ОСІ', en: 'DESCENT • BALANCED' },
    screenLine2: '116 / 119 °C (Δ 3°)',
    summary: {
      uk: 'На гірському спуску гальма нагріваються рівномірно з обох боків осі (різниця в межах 2–4 °C). Алгоритм парного порівняння бачить симетрію і не відволікає водія хибними тривогами.',
      en: 'On a mountain descent both wheels on every axle heat up together within 2–4 °C. Axle-pair differential comparison recognizes symmetric braking load and avoids nuisance false alarms.',
    },
    tone: 'warm',
    buzzerActive: false,
    linkHealthy: true,
    wheels: {
      t1L: { temp: 94, state: 'warm' },
      t1R: { temp: 96, state: 'warm' },
      t2L: { temp: 108, state: 'warm' },
      t2R: { temp: 110, state: 'warm' },
      tr1L: { temp: 114, state: 'warm' },
      tr1R: { temp: 117, state: 'warm' },
      tr2L: { temp: 116, state: 'warm' },
      tr2R: { temp: 119, state: 'warm' },
    },
  },
  {
    id: 'asymmetry',
    tab: { uk: 'Підклинив супорт', en: 'Sticking caliper' },
    screenBadge: { uk: 'ТРИВОГА • П2-ПР', en: 'ALERT • TR2-R' },
    screenLine1: { uk: 'ПРИЧІП • ПАРА 2 ПР', en: 'TRAILER • PAIR 2 R' },
    screenLine2: '148 °C  (Δ +86 °C)',
    summary: {
      uk: 'Праве колесо задньої робочої осі напівпричепа на 86 °C гарячіше за ліве колесо тієї ж осі, а вібрація зростає. Кабінний блок 3.5" вмикає звуковий сигнал і показує точну позицію колеса, а диспетчер отримує сповіщення з координатами.',
      en: 'The right rear working wheel on the semi-trailer runs 86 °C hotter than its left axle mate while vibration rises. The 3.5" cab unit triggers the buzzer with the exact wheel position and alerts the dispatcher with GNSS coordinates.',
    },
    tone: 'alert',
    buzzerActive: true,
    linkHealthy: true,
    wheels: {
      t1L: { temp: 46, state: 'ok' },
      t1R: { temp: 48, state: 'ok' },
      t2L: { temp: 54, state: 'ok' },
      t2R: { temp: 55, state: 'ok' },
      tr1L: { temp: 58, state: 'ok' },
      tr1R: { temp: 60, state: 'ok' },
      tr2L: { temp: 62, state: 'ok' },
      tr2R: { temp: 148, state: 'alert' },
    },
  },
  {
    id: 'linkloss',
    tab: { uk: 'Втрата зв’язку', en: 'Link loss' },
    screenBadge: { uk: 'НЕМАЄ ЗВ’ЯЗКУ ПРИЧЕПА', en: 'TRAILER LINK LOST' },
    screenLine1: { uk: 'ПРИЧІП: ПОШУК МОДУЛЯ', en: 'TRAILER: LINK CHECK' },
    screenLine2: 'ТЯГАЧ OK • ПРИЧІП —',
    summary: {
      uk: 'Система показує, що зв’язку з причепом немає, а не малює «норму». Після підчеплення іншого оснащеного напівпричепа зв’язок відновлюється автоматично без ручного налаштування.',
      en: 'WheelGuard shows that the trailer module is not connected instead of a false normal. Coupling to another equipped semi-trailer pairs automatically with zero manual setup.',
    },
    tone: 'offline',
    buzzerActive: false,
    linkHealthy: false,
    wheels: {
      t1L: { temp: 45, state: 'ok' },
      t1R: { temp: 46, state: 'ok' },
      t2L: { temp: 51, state: 'ok' },
      t2R: { temp: 52, state: 'ok' },
      tr1L: { temp: null, state: 'offline' },
      tr1R: { temp: null, state: 'offline' },
      tr2L: { temp: null, state: 'offline' },
      tr2R: { temp: null, state: 'offline' },
    },
  },
];

const WHEEL_KEYS: readonly WheelKey[] = ['t1L', 't1R', 't2L', 't2R', 'tr1L', 'tr1R', 'tr2L', 'tr2R'];

const TEXT = {
  title: { uk: 'Схема автопоїзда: вид згори', en: 'Rig plan view, top-down' },
  figure: { uk: 'Рисунок 2.', en: 'Figure 2.' },
  caption: {
    uk: 'Автопоїзд згори в чотирьох дорожніх сценаріях. Значення температур ілюстративні.',
    en: 'The rig from above in four road scenarios. Temperatures are illustrative.',
  },
  hint: {
    uk: 'Оберіть сценарій і подивіться, що бачать водій і диспетчер.',
    en: 'Pick a scenario to see what the driver and dispatcher see.',
  },
  tablist: { uk: 'Сценарії роботи WheelGuard', en: 'WheelGuard operating scenarios' },
  front: { uk: 'Кабіна', en: 'Cab' },
  cabUnit: { uk: 'Кабінний блок 3.5″', en: '3.5″ cab unit' },
  tractor: { uk: 'Тягач', en: 'Tractor' },
  trailer: { uk: 'Напівпричіп', en: 'Semi-trailer' },
  module1: { uk: 'Модуль 1', en: 'Module 1' },
  module2: { uk: 'Модуль 2', en: 'Module 2' },
  axle: { uk: 'Вісь', en: 'Axle' },
  lift: { uk: 'Підйомна вісь, без датчиків', en: 'Lift axle, unmonitored' },
  hitch: { uk: 'Сідло', en: 'Fifth wheel' },
  linkOk: { uk: 'бездротовий канал на зв’язку', en: 'wireless link connected' },
  linkLost: { uk: 'немає зв’язку з причепом', en: 'trailer link lost' },
  left: { uk: 'ліве', en: 'left' },
  right: { uk: 'праве', en: 'right' },
  noData: { uk: 'немає даних', en: 'no data' },
  screen: { uk: '3.5″ екран у кабіні', en: '3.5″ cab screen' },
  buzzerOn: { uk: 'Зумер увімкнено', en: 'Buzzer on' },
  buzzerOff: { uk: 'Зумер мовчить', en: 'Buzzer silent' },
  modules: { uk: 'Модулів на автопоїзд', en: 'Modules per rig' },
  modulesValue: { uk: '2 (4 + 4 колеса)', en: '2 (4 + 4 wheels)' },
  sims: { uk: 'SIM-карток', en: 'SIM cards' },
  simsValue: { uk: '1, у кабіні', en: '1, in the cab' },
  legendSensor: { uk: 'датчик на ступиці', en: 'hub sensor' },
  legendWarm: { uk: 'симетричний нагрів', en: 'symmetric heat' },
  legendAlert: { uk: 'тривога', en: 'alert' },
  legendOffline: { uk: 'немає даних', en: 'no data' },
} as const satisfies Record<string, Copy>;

const STATE_NAMES: Record<WheelState, Copy> = {
  ok: { uk: 'норма', en: 'normal' },
  warm: { uk: 'симетричний нагрів', en: 'symmetric heat' },
  alert: { uk: 'тривога', en: 'alert' },
  offline: { uk: 'немає зв’язку', en: 'no link' },
};

const TONE_TEXT: Record<Tone, string> = {
  neutral: 'text-ink',
  warm: 'text-[#92400E]',
  alert: 'text-[#B91C1C]',
  offline: 'text-ink-muted',
};

const SCREEN_TONE: Record<Tone, string> = {
  neutral: 'text-white',
  warm: 'text-[#FBBF24]',
  alert: 'text-[#F87171]',
  offline: 'text-[#94A3B8]',
};

/* Three columns per axle: left wheel, axle beam, right wheel. */
const AXLE_GRID =
  'grid grid-cols-[minmax(0,1fr)_4.5rem_minmax(0,1fr)] items-center gap-2 sm:grid-cols-[minmax(0,1fr)_6rem_minmax(0,1fr)]';

function readTemps(scenario: ScenarioConfig): Record<WheelKey, number | null> {
  const out = {} as Record<WheelKey, number | null>;
  for (const key of WHEEL_KEYS) out[key] = scenario.wheels[key].temp;
  return out;
}

/** Temperatures climb or cool toward the new scenario instead of snapping. */
function useTweenedTemps(scenario: ScenarioConfig, reducedMotion: boolean) {
  const [display, setDisplay] = useState(() => readTemps(scenario));
  const currentRef = useRef(display);

  useEffect(() => {
    const target = readTemps(scenario);
    if (reducedMotion) {
      currentRef.current = target;
      setDisplay(target);
      return;
    }
    const from = { ...currentRef.current };
    const start = performance.now();
    const duration = 720;
    let frame = 0;
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = p === 1 ? 1 : 1 - Math.pow(2, -10 * p);
      const next = {} as Record<WheelKey, number | null>;
      for (const key of WHEEL_KEYS) {
        const a = from[key];
        const b = target[key];
        next[key] = a === null || b === null ? b : Math.round(a + (b - a) * eased);
      }
      currentRef.current = next;
      setDisplay(next);
      if (p < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [scenario, reducedMotion]);

  return display;
}

function tileClass(state: WheelState): string {
  switch (state) {
    case 'alert':
      return 'wg-alert border-[#B91C1C] bg-[#DC2626] text-white';
    case 'warm':
      return 'border-[#D97706] bg-[#FFFBEB] text-[#78350F]';
    case 'offline':
      return 'border-dashed border-[#94A3B8] bg-canvas text-ink-muted';
    default:
      return 'border-ink bg-white text-ink';
  }
}

function sensorDotClass(state: WheelState): string {
  if (state === 'alert') return 'bg-white';
  if (state === 'offline') return 'bg-[#94A3B8]';
  return 'bg-accent';
}

export function WheelGuardSchematic({ locale }: { locale: Locale }) {
  const [activeId, setActiveId] = useState<ScenarioId>('normal');
  const [reducedMotion, setReducedMotion] = useState(false);
  const [isVisible, setIsVisible] = useState(false);
  const interactedRef = useRef(false);
  const playedIntroRef = useRef(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const tablistRef = useRef<HTMLDivElement | null>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const baseId = useId();
  const scenario = SCENARIOS.find((s) => s.id === activeId) ?? SCENARIOS[0];
  const temps = useTweenedTemps(scenario, reducedMotion);
  const t = (entry: Copy) => entry[locale];
  const panelId = `${baseId}-panel`;
  const tabId = (id: ScenarioId) => `${baseId}-tab-${id}`;
  const tractor = t(TEXT.tractor);
  const trailer = t(TEXT.trailer);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, []);

  // Pause the alarm blink off-screen. On first view, let the caliper case heat up once
  // so the visitor sees the change instead of arriving at a finished alarm.
  useEffect(() => {
    const root = rootRef.current;
    const tablist = tablistRef.current;
    if (!root || !tablist) return;
    let timer = 0;
    // The whole figure can be taller than a phone screen, so visibility for the
    // blink uses any overlap, and the intro waits for the scenario tabs themselves.
    const visibility = new IntersectionObserver((entries) => setIsVisible(Boolean(entries[0]?.isIntersecting)));
    const intro = new IntersectionObserver(
      (entries) => {
        if (!entries[0]?.isIntersecting || playedIntroRef.current || interactedRef.current) return;
        playedIntroRef.current = true;
        timer = window.setTimeout(() => {
          if (!interactedRef.current) setActiveId('asymmetry');
        }, 900);
      },
      { threshold: 1 }
    );
    visibility.observe(root);
    intro.observe(tablist);
    return () => {
      visibility.disconnect();
      intro.disconnect();
      window.clearTimeout(timer);
    };
  }, []);

  const choose = (id: ScenarioId) => {
    interactedRef.current = true;
    setActiveId(id);
  };

  const onTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = SCENARIOS.length - 1;
    let next = -1;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = index === last ? 0 : index + 1;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = index === 0 ? last : index - 1;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = last;
    if (next < 0) return;
    event.preventDefault();
    choose(SCENARIOS[next].id);
    tabRefs.current[next]?.focus();
  };

  const renderWheel = (k: WheelKey, vehicle: string, axle: number, side: 'left' | 'right') => {
    const reading = scenario.wheels[k];
    const value = temps[k];
    return (
      <div
        className={`wg-tile relative flex h-12 items-center justify-center rounded-md border-[1.5px] ${tileClass(reading.state)}`}
      >
        <span
          className={`absolute top-1.5 h-1.5 w-1.5 rounded-full ${side === 'left' ? 'right-1.5' : 'left-1.5'} ${sensorDotClass(reading.state)}`}
          aria-hidden="true"
        />
        <span className="font-mono text-[15px] font-bold tabular-nums" aria-hidden="true">
          {value === null ? '—' : `${value} °C`}
        </span>
        <span className="sr-only">
          {vehicle}, {t(TEXT.axle).toLowerCase()} {axle}, {t(TEXT[side])}:{' '}
          {reading.temp === null ? t(TEXT.noData) : `${reading.temp} °C`}, {t(STATE_NAMES[reading.state])}
        </span>
      </div>
    );
  };

  const renderAxle = (left: WheelKey, right: WheelKey, vehicle: string, axle: number) => (
    <div className={AXLE_GRID}>
      {renderWheel(left, vehicle, axle, 'left')}
      <div className="relative flex h-12 items-center justify-center">
        <span className="absolute inset-x-0 top-1/2 h-[2px] -translate-y-1/2 bg-ink" aria-hidden="true" />
        <span className="relative bg-white px-1.5 text-xs font-semibold text-ink">
          {t(TEXT.axle)} {axle}
        </span>
      </div>
      {renderWheel(right, vehicle, axle, 'right')}
    </div>
  );

  const renderModule = (label: string, dim: boolean) => (
    <div className={AXLE_GRID}>
      <span />
      <span
        className={`wg-tile flex h-8 items-center justify-center border-[1.5px] bg-white text-xs font-bold ${
          dim ? 'border-[#94A3B8] text-ink-muted' : 'border-node-module text-node-module'
        }`}
      >
        {label}
      </span>
      <span />
    </div>
  );

  const linkLine = (
    <div className="flex justify-center py-1.5" aria-hidden="true">
      <span
        className={`wg-tile h-4 w-0 border-l-2 border-dashed ${
          scenario.linkHealthy ? 'border-node-link' : 'border-[#94A3B8]'
        }`}
      />
    </div>
  );

  return (
    <div
      ref={rootRef}
      className={`wg-schematic${isVisible ? ' is-visible' : ''}`}
    >
      <p className="text-sm text-ink-secondary">{t(TEXT.hint)}</p>

      <div
        ref={tablistRef}
        role="tablist"
        aria-label={t(TEXT.tablist)}
        className="mt-3 grid grid-cols-2 gap-px border border-ink bg-ink lg:grid-cols-4"
      >
        {SCENARIOS.map((item, index) => {
          const active = item.id === activeId;
          return (
            <button
              key={item.id}
              ref={(el) => {
                tabRefs.current[index] = el;
              }}
              id={tabId(item.id)}
              type="button"
              role="tab"
              aria-selected={active}
              aria-controls={panelId}
              tabIndex={active ? 0 : -1}
              onClick={() => choose(item.id)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
              className={`min-h-12 px-3 py-2 text-center text-[15px] font-semibold transition-colors duration-150 ${
                active ? 'bg-ink text-white' : 'bg-surface-subtle text-ink-secondary hover:bg-white hover:text-ink'
              }`}
            >
              {t(item.tab)}
            </button>
          );
        })}
      </div>

      <div
        role="tabpanel"
        id={panelId}
        aria-labelledby={tabId(activeId)}
        className="grid border-x border-b border-ink lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]"
      >
        {/* Rig plan, front at the top */}
        <div className="ds-grid border-b border-ink px-4 py-6 sm:px-8 lg:border-b-0 lg:border-r">
          <div className="mx-auto w-full max-w-md">
          <div className="flex items-center justify-center gap-2">
            <span className="border-[1.5px] border-ink bg-white px-3 py-1.5 text-xs font-bold text-ink">
              {t(TEXT.front)}
            </span>
            <span className="border-[1.5px] border-node-cab bg-white px-3 py-1.5 text-xs font-bold text-node-cab">
              {t(TEXT.cabUnit)}
            </span>
          </div>

          <div className="mt-3 border-t border-ink pt-2.5">
            <p className="mb-2 text-xs font-bold uppercase tracking-[0.1em] text-ink">{tractor}</p>
            <div className="space-y-2">
              {renderAxle('t1L', 't1R', tractor, 1)}
              {renderModule(t(TEXT.module1), false)}
              {renderAxle('t2L', 't2R', tractor, 2)}
            </div>
          </div>

          {linkLine}
          <p
            className={`wg-tile text-center text-xs font-semibold ${
              scenario.linkHealthy ? 'text-node-link' : 'text-ink-muted'
            }`}
          >
            {t(TEXT.hitch)} · {scenario.linkHealthy ? t(TEXT.linkOk) : t(TEXT.linkLost)}
          </p>
          {linkLine}

          <div
            className={`wg-tile border-t pt-2.5 ${
              scenario.linkHealthy ? 'border-ink' : 'border-dashed border-[#94A3B8]'
            }`}
          >
            <p className="mb-2 text-xs font-bold uppercase tracking-[0.1em] text-ink">{trailer}</p>
            <div className="space-y-2">
              {renderAxle('tr1L', 'tr1R', trailer, 1)}
              {renderModule(t(TEXT.module2), !scenario.linkHealthy)}
              <div className={AXLE_GRID} aria-hidden="true">
                <span className="h-12 border-[1.5px] border-dashed border-ink/35 bg-white/60" />
                <div className="relative flex h-12 items-center justify-center">
                  <span className="absolute inset-x-0 top-1/2 border-t-2 border-dashed border-ink/40" />
                  <span className="relative bg-white px-1.5 text-xs font-semibold text-ink-muted">
                    {t(TEXT.axle)} 2
                  </span>
                </div>
                <span className="h-12 border-[1.5px] border-dashed border-ink/35 bg-white/60" />
              </div>
              <p className="text-center text-xs text-ink-muted">{t(TEXT.lift)}</p>
              {renderAxle('tr2L', 'tr2R', trailer, 3)}
            </div>
          </div>

          <ul className="mt-3 flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-ink-secondary">
            <li className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
              {t(TEXT.legendSensor)}
            </li>
            <li className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-3.5 border-[1.5px] border-[#D97706] bg-[#FFFBEB]" aria-hidden="true" />
              {t(TEXT.legendWarm)}
            </li>
            <li className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-3.5 bg-[#DC2626]" aria-hidden="true" />
              {t(TEXT.legendAlert)}
            </li>
            <li className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-3.5 border-[1.5px] border-dashed border-[#94A3B8]" aria-hidden="true" />
              {t(TEXT.legendOffline)}
            </li>
          </ul>
          </div>
        </div>

        {/* What the driver sees, and what it means */}
        <div className="flex flex-col gap-4 bg-white px-4 py-6 sm:px-8">
          <figure>
            <div className="bg-black p-4 ring-[6px] ring-inset ring-[#22272F]">
              <div
                key={`screen-${scenario.id}`}
                className="wg-settle flex aspect-[3/2] flex-col items-center justify-center px-4 text-center"
              >
                <p className={`font-mono text-xs font-bold tracking-wide ${SCREEN_TONE[scenario.tone]}`}>
                  {t(scenario.screenBadge)}
                </p>
                <p className="mt-3 font-mono text-xs font-medium tracking-wide text-[#CBD5E1]">{t(scenario.screenLine1)}</p>
                <p className="mt-1.5 font-mono text-xl font-bold tabular-nums text-white sm:text-2xl">
                  {scenario.screenLine2}
                </p>
              </div>
            </div>
            <figcaption className="mt-2 flex items-center justify-between gap-3 text-xs text-ink-muted">
              <span>{t(TEXT.screen)}</span>
              <span className={scenario.buzzerActive ? 'font-semibold text-[#B91C1C]' : undefined}>
                {scenario.buzzerActive ? t(TEXT.buzzerOn) : t(TEXT.buzzerOff)}
              </span>
            </figcaption>
          </figure>

          <div key={scenario.id} className="wg-settle" aria-live="polite">
            <p className={`text-sm font-semibold ${TONE_TEXT[scenario.tone]}`}>{t(scenario.tab)}</p>
            <p className="mt-1 max-w-[62ch] text-sm leading-relaxed text-ink-secondary sm:text-[15px]">
              {t(scenario.summary)}
            </p>
          </div>

          <dl className="mt-auto grid grid-cols-2 gap-4 border-t border-ink pt-4 text-sm">
            <div>
              <dt className="text-ink-muted">{t(TEXT.modules)}</dt>
              <dd className="font-bold tabular-nums text-ink">{t(TEXT.modulesValue)}</dd>
            </div>
            <div>
              <dt className="text-ink-muted">{t(TEXT.sims)}</dt>
              <dd className="font-bold tabular-nums text-ink">{t(TEXT.simsValue)}</dd>
            </div>
          </dl>
        </div>
      </div>
      <p className="ds-caption mt-2.5 text-center">
        <b>{t(TEXT.figure)}</b> {t(TEXT.caption)}
      </p>
    </div>
  );
}
