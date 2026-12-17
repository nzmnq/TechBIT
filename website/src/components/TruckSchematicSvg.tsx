import type { Locale } from '@/lib/site-config';

interface TruckSchematicSvgProps {
  locale: Locale;
  caption?: string;
}

/**
 * Технічна схема нової архітектури у форматі inline SVG із реальними текстовими підписами:
 * по одному рамному модулю на 4 колеса (2 пари) на тягач і на причіп + один прилад з екраном 3,5" у кабіні.
 */
export function TruckSchematicSvg({ locale, caption }: TruckSchematicSvgProps) {
  const isUk = locale === 'uk';

  const t = isUk
    ? {
        title: 'Схема системи з двома рамними модулями по 4 колеса та кабінним приладом',
        desc: 'На тягачі встановлено один модуль на рамі, до якого кабелями підключені 4 колеса (2 пари). На напівпричепі встановлено другий такий самий модуль на 4 колеса двох робочих осей. Обидва модулі напряму без дротів передають дані на кабінний прилад із екраном 3,5 дюйма та поворотною ручкою.',
        cabTitle: 'Прилад у кабіні · 3,5"',
        cabAlert1: 'УВАГА: причіп, пара 2',
        cabAlert2: 'Праве колесо гріється',
        cabMeta: 'ручка «почув» · USB 5 В · 1 SIM',
        tractorBadge: 'Тягач · 1 модуль (4 колеса)',
        trailerBadge: 'Напівпричіп · 1 модуль (4 колеса)',
        wirelessTop: 'Прямий бездротовий зв’язок',
        wirelessSub: 'обидва модулі → кабіна, без перекидок і шлюзів',
        pair1: 'Пара 1',
        pair2: 'Пара 2',
        liftAxle: 'Підйомна вісь',
        leftNormal: 'Ліве: норма',
        rightHot: 'Праве: перегрів',
        moduleCalloutTitle: 'Один модуль на рамі = 4 колеса (2 пари)',
        moduleCalloutSub: 'датчики біля коліс, аналіз і карта пам’яті всередині',
        compareCalloutTitle: 'Порівняння лівого й правого колеса в парі',
        compareCalloutSub: 'різниця вказує на заклинений супорт або ступицю',
        legendNormal: 'Контрольоване колесо',
        legendHot: 'Перегрів / аномалія',
        legendModule: 'Рамний модуль (4 колеса)',
        legendSensor: 'Виносний датчик біля колеса',
      }
    : {
        title: 'System schematic with one 4-wheel frame module per vehicle and an in-cab 3.5-inch display unit',
        desc: 'One sealed frame module on the tractor monitors 4 wheels (2 pairs), and a second identical module on the semi-trailer monitors 4 wheels on two working axles. Both modules transmit directly over wireless to a 3.5-inch dashboard unit with a rotary knob and single SIM.',
        cabTitle: 'In-cab unit · 3.5" screen',
        cabAlert1: 'ALERT: trailer, pair 2',
        cabAlert2: 'Right wheel overheating',
        cabMeta: 'ack knob · USB 5V · 1 SIM',
        tractorBadge: 'Tractor · 1 module (4 wheels)',
        trailerBadge: 'Semi-trailer · 1 module (4 wheels)',
        wirelessTop: 'Direct wireless link',
        wirelessSub: 'both frame modules → cab unit, no extra cables',
        pair1: 'Pair 1',
        pair2: 'Pair 2',
        liftAxle: 'Lift axle',
        leftNormal: 'Left: normal',
        rightHot: 'Right: overheating',
        moduleCalloutTitle: 'One frame module = 4 wheels (2 pairs)',
        moduleCalloutSub: 'wheel-end sensors, local rules & memory card',
        compareCalloutTitle: 'Left vs. right wheel comparison per pair',
        compareCalloutSub: 'asymmetry flags a dragging brake or failing hub',
        legendNormal: 'Monitored wheel',
        legendHot: 'Overheating / anomaly',
        legendModule: 'Frame module (4 wheels)',
        legendSensor: 'Wheel-end sensor cable',
      };

  return (
    <figure className="overflow-hidden rounded-2xl border border-[#24303f] bg-[#11161d] p-4 sm:p-6">
      <div className="overflow-x-auto">
        <svg
          viewBox="0 0 980 462"
          role="img"
          aria-labelledby="truck-schematic-title truck-schematic-desc"
          className="h-auto w-full min-w-[700px]"
        >
          <title id="truck-schematic-title">{t.title}</title>
          <desc id="truck-schematic-desc">{t.desc}</desc>

          <defs>
            <pattern id="tech-grid-v2" width="32" height="32" patternUnits="userSpaceOnUse">
              <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#1e293b" strokeWidth="1" />
            </pattern>
            <radialGradient id="hot-glow-v2" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#ef4444" stopOpacity="0.52" />
              <stop offset="100%" stopColor="#ef4444" stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* Technical grid background */}
          <rect x="0" y="0" width="980" height="462" rx="12" fill="#11161d" />
          <rect x="16" y="16" width="948" height="430" rx="8" fill="url(#tech-grid-v2)" opacity="0.7" />

          {/* Top-left: New 3.5" cab dashboard unit callout (screen left + rotary knob & button right) */}
          <rect
            x="22"
            y="22"
            width="242"
            height="86"
            rx="10"
            fill="#0f172a"
            stroke="#ea580c"
            strokeWidth="1.75"
          />
          {/* Inner 3.5" widescreen viewport */}
          <rect x="31" y="32" width="166" height="52" rx="6" fill="#182230" stroke="#334155" strokeWidth="1" />
          <circle cx="43" cy="45" r="4" fill="#ef4444" />
          <text x="53" y="49" fill="#fed7aa" fontSize="10.8" fontWeight="600">
            {t.cabTitle}
          </text>
          <text x="40" y="64" fill="#f8fafc" fontSize="10">
            {t.cabAlert1}
          </text>
          <text x="40" y="77" fill="#fb923c" fontSize="10" fontWeight="600">
            {t.cabAlert2}
          </text>
          {/* Rotary push-knob + ack button on right side of cab device */}
          <circle cx="230" cy="49" r="13.5" fill="#1e293b" stroke="#94a3b8" strokeWidth="1.75" />
          <circle cx="230" cy="49" r="4.5" fill="#ea580c" />
          <rect x="218" y="70" width="24" height="10" rx="3" fill="#334155" stroke="#94a3b8" strokeWidth="1" />
          <text x="143" y="100" textAnchor="middle" fill="#94a3b8" fontSize="9.6">
            {t.cabMeta}
          </text>
          {/* Dashed leader to cab dashboard icon */}
          <line x1="118" y1="108" x2="118" y2="196" stroke="#ea580c" strokeWidth="1.5" strokeDasharray="3 3" />

          {/* Top-center: Direct wireless link callout */}
          <text x="458" y="38" textAnchor="middle" fill="#fdba74" fontSize="12.5" fontWeight="600">
            {t.wirelessTop}
          </text>
          <text x="458" y="54" textAnchor="middle" fill="#94a3b8" fontSize="10.8">
            {t.wirelessSub}
          </text>
          <line x1="458" y1="64" x2="458" y2="180" stroke="#fb923c" strokeWidth="1.25" strokeDasharray="3 3" />

          {/* Zone badges (clear of both cab unit x<=264 and wireless dashed leader x=458) */}
          <rect x="274" y="82" width="172" height="26" rx="6" fill="#1a2432" stroke="#334155" strokeWidth="1" />
          <text x="360" y="99" textAnchor="middle" fill="#cbd5e1" fontSize="10.8" fontWeight="600">
            {t.tractorBadge}
          </text>

          <rect x="646" y="28" width="246" height="28" rx="6" fill="#1a2432" stroke="#334155" strokeWidth="1" />
          <text x="769" y="47" textAnchor="middle" fill="#cbd5e1" fontSize="12" fontWeight="600">
            {t.trailerBadge}
          </text>

          {/* ================= TRACTOR (2 AXLES / 4 WHEELS -> 1 FRAME MODULE) ================= */}
          <rect x="76" y="148" width="338" height="136" rx="18" fill="#182230" stroke="#475569" strokeWidth="2" />
          {/* Cab outline */}
          <rect x="86" y="158" width="132" height="116" rx="12" fill="#1f2c3d" stroke="#64748b" strokeWidth="1.5" />
          <path d="M 100 172 Q 92 216 100 260" fill="none" stroke="#94a3b8" strokeWidth="2.5" strokeLinecap="round" />

          {/* Compact landscape cab device icon inside cab (clear left of Axle 1) */}
          <rect x="104" y="198" width="34" height="24" rx="4" fill="#0f172a" stroke="#ea580c" strokeWidth="1.75" />
          <rect x="108" y="203" width="16" height="14" rx="2" fill="#1e293b" />
          <circle cx="131" cy="210" r="3.5" fill="#ea580c" />

          {/* Tractor frame rails */}
          <line x1="218" y1="194" x2="402" y2="194" stroke="#334155" strokeWidth="2" />
          <line x1="218" y1="238" x2="402" y2="238" stroke="#334155" strokeWidth="2" />

          {/* Fifth wheel */}
          <circle cx="360" cy="216" r="18" fill="none" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" />

          {/* Tractor Axles (Pair 1 at x=194, Pair 2 at x=360) */}
          {[
            { x: 194, label: t.pair1 },
            { x: 360, label: t.pair2 },
          ].map((axle) => (
            <g key={`tractor-${axle.x}`}>
              <line x1={axle.x} y1="136" x2={axle.x} y2="296" stroke="#94a3b8" strokeWidth="3.5" />
              <rect x={axle.x - 19} y="122" width="38" height="22" rx="5" fill="#0f172a" stroke="#cbd5e1" strokeWidth="2" />
              <rect x={axle.x - 19} y="288" width="38" height="22" rx="5" fill="#0f172a" stroke="#cbd5e1" strokeWidth="2" />
              {/* Wheel-end sensor dots */}
              <circle cx={axle.x} cy="150" r="4" fill="#fb923c" />
              <circle cx={axle.x} cy="282" r="4" fill="#fb923c" />
              <text x={axle.x} y="332" textAnchor="middle" fill="#94a3b8" fontSize="11.5">
                {axle.label}
              </text>
            </g>
          ))}

          {/* 4 shielded sensor cables from Tractor Frame Module (277, 216) to all 4 wheels */}
          <path d="M 263 208 L 222 150 L 198 150" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 263 224 L 222 282 L 198 282" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 291 208 L 332 150 L 356 150" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 291 224 L 332 282 L 356 282" fill="none" stroke="#fb923c" strokeWidth="1.75" />

          {/* Tractor Frame Module (ONE module on frame between axles = 4 wheels) */}
          <rect x="261" y="200" width="32" height="32" rx="6" fill="#ea580c" stroke="#fff7ed" strokeWidth="1.75" />
          <text x="277" y="220" textAnchor="middle" fill="#ffffff" fontSize="11" fontWeight="600">
            4×
          </text>

          {/* ================= WIRELESS LINK BETWEEN BOTH MODULES AND CAB ================= */}
          <path d="M 439 202 Q 458 187 477 202" fill="none" stroke="#ea580c" strokeWidth="2.2" strokeLinecap="round" />
          <path d="M 446 212 Q 458 202 470 212" fill="none" stroke="#fb923c" strokeWidth="2" strokeLinecap="round" />
          <path d="M 439 230 Q 458 245 477 230" fill="none" stroke="#ea580c" strokeWidth="2.2" strokeLinecap="round" />
          <circle cx="458" cy="216" r="3.5" fill="#ea580c" />

          {/* ================= SEMI-TRAILER (2 MONITORED AXLES / 4 WHEELS -> 1 FRAME MODULE) ================= */}
          <rect x="498" y="144" width="436" height="144" rx="10" fill="#182230" stroke="#475569" strokeWidth="2" />
          <line x1="516" y1="194" x2="914" y2="194" stroke="#334155" strokeWidth="2" />
          <line x1="516" y1="238" x2="914" y2="238" stroke="#334155" strokeWidth="2" />

          {/* Middle lift axle (unmonitored in base 4-wheel trailer configuration) */}
          <g opacity="0.52">
            <line x1="714" y1="136" x2="714" y2="296" stroke="#64748b" strokeWidth="2.5" strokeDasharray="5 4" />
            <rect x="695" y="122" width="38" height="22" rx="5" fill="#0f172a" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" />
            <rect x="695" y="288" width="38" height="22" rx="5" fill="#0f172a" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" />
            <text x="714" y="332" textAnchor="middle" fill="#64748b" fontSize="10.5">
              {t.liftAxle}
            </text>
          </g>

          {/* Trailer Monitored Pair 1 (x=592) */}
          <g>
            <line x1="592" y1="136" x2="592" y2="296" stroke="#94a3b8" strokeWidth="3.5" />
            <rect x="573" y="122" width="38" height="22" rx="5" fill="#0f172a" stroke="#cbd5e1" strokeWidth="2" />
            <rect x="573" y="288" width="38" height="22" rx="5" fill="#0f172a" stroke="#cbd5e1" strokeWidth="2" />
            <circle cx="592" cy="150" r="4" fill="#fb923c" />
            <circle cx="592" cy="282" r="4" fill="#fb923c" />
            <text x="592" y="332" textAnchor="middle" fill="#94a3b8" fontSize="11.5">
              {t.pair1}
            </text>
          </g>

          {/* Trailer Monitored Pair 2 (x=836 — right wheel HOT) */}
          <g>
            <line x1="836" y1="136" x2="836" y2="296" stroke="#94a3b8" strokeWidth="3.5" />
            <rect x="817" y="122" width="38" height="22" rx="5" fill="#0f172a" stroke="#cbd5e1" strokeWidth="2" />
            <circle cx="836" cy="299" r="34" fill="url(#hot-glow-v2)" />
            <rect x="817" y="288" width="38" height="22" rx="5" fill="#451212" stroke="#ef4444" strokeWidth="2.5" />
            <circle cx="836" cy="150" r="4" fill="#fb923c" />
            <circle cx="836" cy="282" r="4.5" fill="#ef4444" />
            <text x="836" y="332" textAnchor="middle" fill="#fca5a5" fontSize="11.5" fontWeight="600">
              {t.pair2}
            </text>
          </g>

          {/* 4 shielded sensor cables from Trailer Frame Module (714, 216) to Pair 1 & Pair 2 */}
          <path d="M 698 208 L 636 150 L 596 150" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 698 224 L 636 282 L 596 282" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 730 208 L 792 150 L 832 150" fill="none" stroke="#fb923c" strokeWidth="1.75" />
          <path d="M 730 224 L 792 282 L 832 282" fill="none" stroke="#ef4444" strokeWidth="2" />

          {/* Trailer Frame Module (ONE module on trailer frame = 4 wheels) */}
          <rect x="698" y="200" width="32" height="32" rx="6" fill="#ea580c" stroke="#fff7ed" strokeWidth="1.75" />
          <text x="714" y="220" textAnchor="middle" fill="#ffffff" fontSize="11" fontWeight="600">
            4×
          </text>

          {/* Left vs right comparison labels on Trailer Pair 2 */}
          <text x="836" y="109" textAnchor="middle" fill="#86efac" fontSize="11.5" fontWeight="600">
            {t.leftNormal}
          </text>
          <path
            d="M 857 299 H 888 V 366 H 860"
            fill="none"
            stroke="#ef4444"
            strokeWidth="1.5"
            strokeDasharray="3 3"
          />
          <text x="738" y="384" textAnchor="middle" fill="#fca5a5" fontSize="12" fontWeight="600">
            {t.rightHot} — {t.compareCalloutTitle}
          </text>
          <text x="738" y="401" textAnchor="middle" fill="#cbd5e1" fontSize="10.8">
            {t.compareCalloutSub}
          </text>

          {/* Frame module callout (clean vertical drop from Tractor Module between Pair 1 & Pair 2) */}
          <path
            d="M 277 232 V 366 H 330"
            fill="none"
            stroke="#94a3b8"
            strokeWidth="1.25"
            strokeDasharray="3 3"
          />
          <text x="396" y="384" textAnchor="middle" fill="#f8fafc" fontSize="12" fontWeight="600">
            {t.moduleCalloutTitle}
          </text>
          <text x="396" y="401" textAnchor="middle" fill="#94a3b8" fontSize="10.8">
            {t.moduleCalloutSub}
          </text>

          {/* Bottom-left compact legend */}
          <g transform="translate(28, 368)">
            <rect x="0" y="0" width="16" height="10" rx="2" fill="#0f172a" stroke="#cbd5e1" strokeWidth="1.5" />
            <text x="24" y="9" fill="#cbd5e1" fontSize="10.8">
              {t.legendNormal}
            </text>

            <rect x="0" y="18" width="16" height="10" rx="2" fill="#451212" stroke="#ef4444" strokeWidth="1.75" />
            <text x="24" y="27" fill="#fca5a5" fontSize="10.8">
              {t.legendHot}
            </text>

            <rect x="1" y="35" width="14" height="14" rx="3" fill="#ea580c" stroke="#fff7ed" strokeWidth="1" />
            <text x="24" y="46" fill="#fdba74" fontSize="10.8">
              {t.legendModule}
            </text>

            <line x1="0" y1="60" x2="16" y2="60" stroke="#fb923c" strokeWidth="2" />
            <circle cx="16" cy="60" r="2.8" fill="#fb923c" />
            <text x="24" y="64" fill="#cbd5e1" fontSize="10.8">
              {t.legendSensor}
            </text>
          </g>
        </svg>
      </div>

      {caption && (
        <figcaption className="mt-3 border-t border-[#24303f] pt-3 text-sm text-[#9aa6b5]">
          {caption}
        </figcaption>
      )}
    </figure>
  );
}
