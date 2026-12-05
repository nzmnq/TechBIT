import type { Locale } from '@/lib/site-config';

interface TruckSchematicSvgProps {
  locale: Locale;
  caption?: string;
}

/**
 * Технічна схема п'ятиосьової фури у форматі inline SVG із реальними текстовими підписами
 * (розділи 6.2 та 8 плану — текст у SVG читається пошуковиками й скрінрідерами).
 */
export function TruckSchematicSvg({ locale, caption }: TruckSchematicSvgProps) {
  const isUk = locale === 'uk';

  const t = isUk
    ? {
        title: 'Схема розміщення датчиків на п’ятиосьовій фурі з причепом',
        desc: 'Двовісний тягач і тривісний напівпричіп. На кожній із п’яти осей встановлено датчик температури й вібрації, який порівнює ліве й праве колесо. Причіп передає дані в кабіну без дротів, а водій бачить попередження на екрані.',
        tractorLabel: 'Тягач (2 осі)',
        trailerLabel: 'Напівпричіп (3 осі)',
        cabLabel: 'Екран у кабіні водія',
        cabAlertLine1: 'УВАГА: причіп, вісь 4',
        cabAlertLine2: 'Праве колесо гріється',
        wirelessLabel: 'Бездротовий зв’язок',
        wirelessSub: 'без дротів між тягачем і причепом',
        sensorLabel: 'Датчик на осі',
        sensorSub: 'температура + вібрація обох коліс',
        axle1: 'Вісь 1',
        axle2: 'Вісь 2',
        axle3: 'Вісь 3',
        axle4: 'Вісь 4',
        axle5: 'Вісь 5',
        leftNormal: 'Ліве: норма',
        rightHot: 'Праве: перегрів',
        compareTitle: 'Порівняння лівого і правого колеса',
        compareSub: 'різниця на одній осі вказує на заклинене гальмо або ступицю',
        legendNormal: 'Колесо в нормі',
        legendHot: 'Перегрів / аномалія',
        legendSensor: 'Датчик на осі (5 шт.)',
      }
    : {
        title: 'Five-axle tractor and semi-trailer wheel and brake sensor schematic',
        desc: 'A two-axle tractor and three-axle semi-trailer. A temperature and vibration sensor on each of the five axles compares left and right wheels. The trailer connects wirelessly to the cab display.',
        tractorLabel: 'Tractor (2 axles)',
        trailerLabel: 'Semi-trailer (3 axles)',
        cabLabel: 'In-cab driver display',
        cabAlertLine1: 'ALERT: trailer axle 4',
        cabAlertLine2: 'Right wheel overheating',
        wirelessLabel: 'Wireless trailer link',
        wirelessSub: 'no cables to unplug on swap',
        sensorLabel: 'Axle sensor',
        sensorSub: 'temperature + vibration of both wheels',
        axle1: 'Axle 1',
        axle2: 'Axle 2',
        axle3: 'Axle 3',
        axle4: 'Axle 4',
        axle5: 'Axle 5',
        leftNormal: 'Left: normal',
        rightHot: 'Right: overheating',
        compareTitle: 'Left vs. right wheel comparison',
        compareSub: 'asymmetry on one axle points to a dragging brake or failing hub',
        legendNormal: 'Normal wheel',
        legendHot: 'Overheating / anomaly',
        legendSensor: 'Axle sensor (5 units)',
      };

  const axlePositions = [
    { x: 192, label: t.axle1, hot: false },
    { x: 352, label: t.axle2, hot: false },
    { x: 598, label: t.axle3, hot: false },
    { x: 718, label: t.axle4, hot: true },
    { x: 838, label: t.axle5, hot: false },
  ];

  return (
    <figure className="overflow-hidden rounded-2xl border border-[#24303f] bg-[#11161d] p-4 sm:p-6">
      <div className="overflow-x-auto">
        <svg
          viewBox="0 0 980 440"
          role="img"
          aria-labelledby="truck-schematic-title truck-schematic-desc"
          className="h-auto w-full min-w-[680px]"
        >
          <title id="truck-schematic-title">{t.title}</title>
          <desc id="truck-schematic-desc">{t.desc}</desc>

          <defs>
            <pattern id="tech-grid" width="32" height="32" patternUnits="userSpaceOnUse">
              <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#1e293b" strokeWidth="1" />
            </pattern>
            <radialGradient id="hot-glow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#ef4444" stopOpacity="0.48" />
              <stop offset="100%" stopColor="#ef4444" stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* Technical background grid */}
          <rect x="0" y="0" width="980" height="440" rx="12" fill="#11161d" />
          <rect x="16" y="16" width="948" height="408" rx="8" fill="url(#tech-grid)" opacity="0.7" />

          {/* Dedicated In-cab display callout panel (top-left, completely clear of Axle 1) */}
          <rect
            x="28"
            y="26"
            width="216"
            height="72"
            rx="9"
            fill="#0f172a"
            stroke="#ea580c"
            strokeWidth="1.75"
          />
          <circle cx="46" cy="46" r="4.5" fill="#ef4444" />
          <text x="58" y="50" fill="#fed7aa" fontSize="12" fontWeight="600">
            {t.cabLabel}
          </text>
          <text x="42" y="70" fill="#f8fafc" fontSize="11">
            {t.cabAlertLine1}
          </text>
          <text x="42" y="86" fill="#fb923c" fontSize="11" fontWeight="600">
            {t.cabAlertLine2}
          </text>
          <line
            x1="128"
            y1="98"
            x2="128"
            y2="192"
            stroke="#ea580c"
            strokeWidth="1.5"
            strokeDasharray="3 3"
          />

          {/* Zone headers positioned cleanly with zero overlap */}
          <rect x="260" y="78" width="144" height="26" rx="6" fill="#1a2432" stroke="#334155" strokeWidth="1" />
          <text x="332" y="95" textAnchor="middle" fill="#cbd5e1" fontSize="12.5" fontWeight="600">
            {t.tractorLabel}
          </text>

          <rect x="614" y="30" width="212" height="28" rx="6" fill="#1a2432" stroke="#334155" strokeWidth="1" />
          <text x="720" y="49" textAnchor="middle" fill="#cbd5e1" fontSize="13" fontWeight="600">
            {t.trailerLabel}
          </text>

          {/* Wireless callout (top-center, clear of both badges) */}
          <text x="447" y="42" textAnchor="middle" fill="#fdba74" fontSize="12.5" fontWeight="600">
            {t.wirelessLabel}
          </text>
          <text x="447" y="58" textAnchor="middle" fill="#94a3b8" fontSize="11">
            {t.wirelessSub}
          </text>
          <line x1="447" y1="68" x2="447" y2="178" stroke="#fb923c" strokeWidth="1.25" strokeDasharray="3 3" />

          {/* Tractor top-down chassis */}
          <rect
            x="78"
            y="142"
            width="332"
            height="136"
            rx="18"
            fill="#182230"
            stroke="#475569"
            strokeWidth="2"
          />
          {/* Cab outline */}
          <rect
            x="88"
            y="152"
            width="136"
            height="116"
            rx="12"
            fill="#1f2c3d"
            stroke="#64748b"
            strokeWidth="1.5"
          />
          {/* Windshield arc */}
          <path d="M 102 166 Q 94 210 102 254" fill="none" stroke="#94a3b8" strokeWidth="2.5" strokeLinecap="round" />

          {/* Compact dashboard display icon inside cab, well clear left of Axle 1 */}
          <rect x="114" y="194" width="28" height="32" rx="5" fill="#0f172a" stroke="#ea580c" strokeWidth="1.75" />
          <circle cx="128" cy="205" r="3" fill="#ef4444" />
          <line x1="120" y1="215" x2="136" y2="215" stroke="#fdba74" strokeWidth="2" strokeLinecap="round" />

          {/* Fifth wheel coupling */}
          <circle cx="352" cy="210" r="18" fill="none" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" />

          {/* Trailer top-down chassis */}
          <rect
            x="484"
            y="138"
            width="446"
            height="144"
            rx="10"
            fill="#182230"
            stroke="#475569"
            strokeWidth="2"
          />

          {/* Longitudinal chassis rails */}
          <line x1="224" y1="188" x2="398" y2="188" stroke="#334155" strokeWidth="2" />
          <line x1="224" y1="232" x2="398" y2="232" stroke="#334155" strokeWidth="2" />
          <line x1="502" y1="188" x2="910" y2="188" stroke="#334155" strokeWidth="2" />
          <line x1="502" y1="232" x2="910" y2="232" stroke="#334155" strokeWidth="2" />

          {/* Wireless link waves between trailer and tractor */}
          <path d="M 428 196 Q 447 181 466 196" fill="none" stroke="#ea580c" strokeWidth="2.2" strokeLinecap="round" />
          <path d="M 435 206 Q 447 196 459 206" fill="none" stroke="#fb923c" strokeWidth="2" strokeLinecap="round" />
          <path d="M 428 224 Q 447 239 466 224" fill="none" stroke="#ea580c" strokeWidth="2.2" strokeLinecap="round" />
          <circle cx="447" cy="210" r="3.5" fill="#ea580c" />

          {/* Render all 5 axles, wheels, and central axle sensors */}
          {axlePositions.map((axle) => (
            <g key={axle.label}>
              <line x1={axle.x} y1="130" x2={axle.x} y2="290" stroke="#94a3b8" strokeWidth="3.5" />

              {/* Left (top) wheel */}
              <rect
                x={axle.x - 19}
                y="116"
                width="38"
                height="22"
                rx="5"
                fill="#0f172a"
                stroke="#cbd5e1"
                strokeWidth="2"
              />

              {/* Right (bottom) wheel — highlighted hot on Axle 4 */}
              {axle.hot && <circle cx={axle.x} cy="293" r="34" fill="url(#hot-glow)" />}
              <rect
                x={axle.x - 19}
                y="282"
                width="38"
                height="22"
                rx="5"
                fill={axle.hot ? '#451212' : '#0f172a'}
                stroke={axle.hot ? '#ef4444' : '#cbd5e1'}
                strokeWidth={axle.hot ? '2.5' : '2'}
              />

              {/* Axle sensor module in center */}
              <rect
                x={axle.x - 10}
                y="200"
                width="20"
                height="20"
                rx="4"
                fill="#ea580c"
                stroke="#fff7ed"
                strokeWidth="1.5"
              />
              <circle cx={axle.x} cy="210" r="3" fill="#fff7ed" />

              {/* Axle label */}
              <text
                x={axle.x}
                y="325"
                textAnchor="middle"
                fill={axle.hot ? '#fca5a5' : '#94a3b8'}
                fontSize="12"
                fontWeight={axle.hot ? '600' : '400'}
              >
                {axle.label}
              </text>
            </g>
          ))}

          {/* Sensor callout pointing to Axle 2 via clean elbow (avoids wheel & Axle 2 label) */}
          <path
            d="M 342 210 H 294 V 356 H 336"
            fill="none"
            stroke="#94a3b8"
            strokeWidth="1.25"
            strokeDasharray="3 3"
          />
          <text x="352" y="372" textAnchor="middle" fill="#f8fafc" fontSize="12.5" fontWeight="600">
            {t.sensorLabel}
          </text>
          <text x="352" y="388" textAnchor="middle" fill="#94a3b8" fontSize="11">
            {t.sensorSub}
          </text>

          {/* Left vs right comparison callout on Axle 4 (clean right elbow avoids Axle 4 label) */}
          <text x="718" y="104" textAnchor="middle" fill="#86efac" fontSize="11.5" fontWeight="600">
            {t.leftNormal}
          </text>
          <path
            d="M 738 293 H 768 V 352"
            fill="none"
            stroke="#ef4444"
            strokeWidth="1.5"
            strokeDasharray="3 3"
          />
          <text x="718" y="368" textAnchor="middle" fill="#fca5a5" fontSize="12.5" fontWeight="600">
            {t.rightHot} — {t.compareTitle}
          </text>
          <text x="718" y="385" textAnchor="middle" fill="#cbd5e1" fontSize="11">
            {t.compareSub}
          </text>

          {/* Bottom-left compact legend */}
          <g transform="translate(32, 366)">
            <rect x="0" y="0" width="16" height="10" rx="2" fill="#0f172a" stroke="#cbd5e1" strokeWidth="1.5" />
            <text x="24" y="9" fill="#cbd5e1" fontSize="11">
              {t.legendNormal}
            </text>

            <rect x="0" y="18" width="16" height="10" rx="2" fill="#451212" stroke="#ef4444" strokeWidth="1.75" />
            <text x="24" y="27" fill="#fca5a5" fontSize="11">
              {t.legendHot}
            </text>

            <rect x="0" y="36" width="12" height="12" rx="2.5" fill="#ea580c" stroke="#fff7ed" strokeWidth="1" />
            <text x="24" y="46" fill="#fdba74" fontSize="11">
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
