'use client';

import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import type { Locale } from '@/lib/site-config';

/*
 * Plan view of the rig, drawn top-down the way a fleet manager or driver reads
 * wheel positions: cab at the top, tractor axles, fifth wheel, trailer axles.
 * Plain HTML, so values stay real text at every width and never scroll sideways.
 * Colour only marks wheel state: normal is uncoloured, warm is amber, alert is red,
 * no data is slate.
 */

type ScenarioId = 'normal' | 'downhill' | 'overheat' | 'swap';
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
  screenLine2: Copy;
  summary: Copy;
  tone: Tone;
  buzzerActive: boolean;
  linkHealthy: boolean;
  wheels: Record<WheelKey, WheelReading>;
}

/* Story order: calm first, then descent without false alarm, then real overheat, then trailer swap. */
const SCENARIOS: readonly ScenarioConfig[] = [
  {
    id: 'normal',
    tab: { uk: 'Штатний рух', en: 'Normal cruise' },
    screenBadge: { uk: 'НОРМА • АВТОПОЇЗД', en: 'NORMAL • RIG OK' },
    screenLine1: { uk: 'ВСІ КОЛЕСА В НОРМІ', en: 'ALL WHEELS NORMAL' },
    screenLine2: { uk: 'Робочий режим', en: 'Steady state' },
    summary: {
      uk: 'Усі контрольовані колеса тягача та напівпричепа працюють у штатному діапазоні. Екран 3.5″ у кабіні показує спокійний статус і не відволікає водія.',
      en: 'All monitored tractor and semi-trailer wheels are operating within normal range. The 3.5″ cab display stays calm without distracting the driver.',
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
    screenBadge: { uk: 'РОБОЧЕ НАВАНТАЖЕННЯ', en: 'NORMAL BRAKING LOAD' },
    screenLine1: { uk: 'СПУСК • БЕЗ ТРИВОГ', en: 'DESCENT • NO ALARM' },
    screenLine2: { uk: 'Контроль активний', en: 'Monitoring active' },
    summary: {
      uk: 'На гірському спуску гальма природно нагріваються сильніше. Власний алгоритм WheelGuard розпізнає штатний режим гальмування й відсіює хибні тривоги, не відволікаючи водія.',
      en: 'On long mountain descents brakes naturally run hotter. WheelGuard’s proprietary algorithm recognizes normal braking load and filters out false alarms.',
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
    id: 'overheat',
    tab: { uk: 'Підклинив супорт', en: 'Sticking caliper' },
    screenBadge: { uk: 'ТРИВОГА • ПРИЧІП', en: 'ALERT • TRAILER' },
    screenLine1: { uk: 'ЗАДНЯ ВІСЬ • ПРАВЕ', en: 'REAR AXLE • RIGHT' },
    screenLine2: { uk: 'ПЕРЕГРІВ • 148 °C', en: 'OVERHEAT • 148 °C' },
    summary: {
      uk: 'Власний алгоритм завчасно виявляє небезпечний перегрів конкретного колеса напівпричепа. Кабінний блок 3.5″ вмикає звуковий сигнал і показує точну позицію колеса, а диспетчер отримує сповіщення з координатами.',
      en: 'WheelGuard’s proprietary algorithm detects abnormal overheating on a specific semi-trailer wheel early. The 3.5″ cab unit sounds the buzzer with the exact wheel position and alerts dispatch with GNSS coordinates.',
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
    id: 'swap',
    tab: { uk: 'Перечеплення причепа', en: 'Trailer swap' },
    screenBadge: { uk: 'ПРИЧІП ВІД’ЄДНАНО', en: 'TRAILER DISCONNECTED' },
    screenLine1: { uk: 'ОЧІКУВАННЯ ПРИЧЕПА', en: 'AUTO-CONNECT READY' },
    screenLine2: { uk: 'Тягач під контролем', en: 'Tractor monitored' },
    summary: {
      uk: 'Якщо тягач їде без оснащеного причепа або перечіплюється, система чесно показує статус і не малює «норму». Після зчеплення з іншим оснащеним причепом контроль відновлюється автоматично без дій водія.',
      en: 'When the tractor runs bobtail or swaps trailers, WheelGuard clearly shows trailer status instead of false green. Coupling to another equipped semi-trailer restores monitoring automatically with zero driver setup.',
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
  figure: { uk: 'Рисунок 2.', en: 'Figure 2.' },
  caption: {
    uk: 'Приклад відображення стану коліс автопоїзда в чотирьох дорожніх ситуаціях. Показники ілюстративні.',
    en: 'Illustrative top-down view of rig status across four real road scenarios.',
  },
  hint: {
    uk: 'Оберіть дорожню ситуацію і подивіться, що бачать водій і диспетчер.',
    en: 'Pick a road scenario to see what the driver and dispatcher see.',
  },
  tablist: { uk: 'Дорожні сценарії WheelGuard', en: 'WheelGuard road scenarios' },
  front: { uk: 'Кабіна', en: 'Cab' },
  cabUnit: { uk: 'Екран водія 3.5″', en: '3.5″ driver screen' },
  tractor: { uk: 'Тягач', en: 'Tractor' },
  trailer: { uk: 'Напівпричіп', en: 'Semi-trailer' },
  axle: { uk: 'Вісь', en: 'Axle' },
  lift: { uk: 'Підйомна вісь (опціонально)', en: 'Lift axle (optional)' },
  hitch: { uk: 'Зчеплення', en: 'Coupling' },
  linkOk: { uk: 'автоматичний зв’язок активний', en: 'automatic trailer connection active' },
  linkLost: { uk: 'причіп від’єднано', en: 'trailer disconnected' },
  left: { uk: 'ліве', en: 'left' },
  right: { uk: 'праве', en: 'right' },
  noData: { uk: 'немає даних', en: 'no data' },
  screen: { uk: '3.5″ екран у кабіні', en: '3.5″ cab screen' },
  buzzerOn: { uk: 'Звукова тривога', en: 'Audible alert' },
  buzzerOff: { uk: 'Спокійний режим', en: 'Silent mode' },
  coverage: { uk: 'Охоплення рейсу', en: 'Rig coverage' },
  coverageValue: { uk: 'Тягач + напівпричіп', en: 'Tractor + semi-trailer' },
  sims: { uk: 'SIM-карток на автопоїзд', en: 'SIM cards per rig' },
  simsValue: { uk: '1, у кабіні', en: '1, in the cab' },
  legendSensor: { uk: 'точка контролю', en: 'monitored wheel' },
  legendWarm: { uk: 'робочий нагрів', en: 'normal braking heat' },
  legendAlert: { uk: 'перегрів (тривога)', en: 'overheat alert' },
  legendOffline: { uk: 'від’єднано', en: 'disconnected' },
} as const satisfies Record<string, Copy>;

const STATE_NAMES: Record<WheelState, Copy> = {
  ok: { uk: 'норма', en: 'normal' },
  warm: { uk: 'робочий нагрів', en: 'normal braking heat' },
  alert: { uk: 'тривога', en: 'alert' },
  offline: { uk: 'від’єднано', en: 'disconnected' },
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

  useEffect(() => {
    const root = rootRef.current;
    const tablist = tablistRef.current;
    if (!root || !tablist) return;
    let timer = 0;
    const visibility = new IntersectionObserver((entries) => setIsVisible(Boolean(entries[0]?.isIntersecting)));
    const intro = new IntersectionObserver(
      (entries) => {
        if (!entries[0]?.isIntersecting || playedIntroRef.current || interactedRef.current) return;
        playedIntroRef.current = true;
        timer = window.setTimeout(() => {
          if (!interactedRef.current) setActiveId('overheat');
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
              <div className="space-y-3">
                {renderAxle('t1L', 't1R', tractor, 1)}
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
              <div className="space-y-2.5">
                {/* Trailer axle 1 is the optional lift axle. */}
                <div className={AXLE_GRID} aria-hidden="true">
                  <span className="h-12 border-[1.5px] border-dashed border-ink/35 bg-white/60" />
                  <div className="relative flex h-12 items-center justify-center">
                    <span className="absolute inset-x-0 top-1/2 border-t-2 border-dashed border-ink/40" />
                    <span className="relative bg-white px-1.5 text-xs font-semibold text-ink-muted">
                      {t(TEXT.axle)} 1
                    </span>
                  </div>
                  <span className="h-12 border-[1.5px] border-dashed border-ink/35 bg-white/60" />
                </div>
                <p className="text-center text-xs text-ink-muted">{t(TEXT.lift)}</p>
                {renderAxle('tr1L', 'tr1R', trailer, 2)}
                {renderAxle('tr2L', 'tr2R', trailer, 3)}
              </div>
            </div>

            <ul className="mt-4 flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-ink-secondary">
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
                  {t(scenario.screenLine2)}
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
              <dt className="text-ink-muted">{t(TEXT.coverage)}</dt>
              <dd className="font-bold text-ink">{t(TEXT.coverageValue)}</dd>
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
