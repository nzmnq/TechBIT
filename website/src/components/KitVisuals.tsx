import type { Locale } from '@/lib/site-config';

/**
 * 1. Один рамний модуль на 4 колеса (2 пари) + карта пам'яті + 12/24 В
 */
export function AxleSensorIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема одного рамного модуля на чотири колеса (дві пари)'
          : 'Diagram of one frame module monitoring four wheels (two pairs)'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      {/* Two wheel pairs (4 wheels) */}
      <rect x="20" y="18" width="22" height="14" rx="3.5" fill="#1e293b" />
      <rect x="20" y="76" width="22" height="14" rx="3.5" fill="#1e293b" />
      <rect x="198" y="18" width="22" height="14" rx="3.5" fill="#1e293b" />
      <rect x="198" y="76" width="22" height="14" rx="3.5" fill="#1e293b" />
      <line x1="31" y1="32" x2="31" y2="76" stroke="#94a3b8" strokeWidth="2.5" />
      <line x1="209" y1="32" x2="209" y2="76" stroke="#94a3b8" strokeWidth="2.5" />

      {/* 4 sensor cables radiating from central frame module */}
      <path d="M 96 48 L 56 25 L 42 25" fill="none" stroke="#c2410c" strokeWidth="1.8" />
      <path d="M 96 60 L 56 83 L 42 83" fill="none" stroke="#c2410c" strokeWidth="1.8" />
      <path d="M 144 48 L 184 25 L 198 25" fill="none" stroke="#c2410c" strokeWidth="1.8" />
      <path d="M 144 60 L 184 83 L 198 83" fill="none" stroke="#c2410c" strokeWidth="1.8" />

      {/* Single central frame module */}
      <rect x="94" y="36" width="52" height="36" rx="7" fill="#11161d" stroke="#c2410c" strokeWidth="2.2" />
      <text x="120" y="58" textAnchor="middle" fill="#ffffff" fontSize="12" fontWeight="600">
        4×
      </text>

      <text x="120" y="108" textAnchor="middle" fill="#475261" fontSize="10.5" fontWeight="600">
        {locale === 'uk' ? '1 модуль на рамі · 4 колеса · 12/24 В' : '1 frame module · 4 wheels · 12/24V'}
      </text>
    </svg>
  );
}

/**
 * 2. Кабінний прилад із екраном 3,5", поворотною ручкою та кнопкою (USB 5 В + 1 SIM)
 */
export function CabScreenIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема кабінного приладу з екраном 3,5 дюйма та поворотною ручкою'
          : 'Diagram of the 3.5-inch dashboard cab display with rotary knob'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      {/* Landscape Spotify-Car-Thing-style housing */}
      <rect x="34" y="18" width="172" height="72" rx="11" fill="#11161d" stroke="#334155" strokeWidth="2" />
      {/* 3.5" screen on left */}
      <rect x="44" y="27" width="108" height="54" rx="6" fill="#1a2432" stroke="#475569" strokeWidth="1" />
      <circle cx="58" cy="43" r="4.5" fill="#ef4444" />
      <rect x="68" y="39" width="72" height="7" rx="2.5" fill="#fdba74" />
      <rect x="54" y="55" width="84" height="5" rx="2" fill="#94a3b8" />
      <rect x="54" y="66" width="56" height="5" rx="2" fill="#64748b" />

      {/* Rotary push-knob + button on right */}
      <circle cx="179" cy="45" r="14" fill="#1e293b" stroke="#cbd5e1" strokeWidth="1.8" />
      <circle cx="179" cy="45" r="4.5" fill="#ea580c" />
      <rect x="167" y="67" width="24" height="9" rx="3" fill="#334155" stroke="#94a3b8" strokeWidth="1" />

      <text x="120" y="108" textAnchor="middle" fill="#475261" fontSize="10.5" fontWeight="600">
        {locale === 'uk' ? 'Екран 3,5" · ручка «почув» · USB 5 В' : '3.5" screen · ack knob · USB 5V'}
      </text>
    </svg>
  );
}

/**
 * 3. Прямий бездротовий зв'язок обох модулів із кабіною (без перекидок і шлюзів)
 */
export function WirelessBridgeIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема прямого бездротового зв’язку модулів тягача та причепа з кабіною'
          : 'Diagram of direct wireless link from tractor and trailer modules to the cab unit'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      <rect x="16" y="18" width="60" height="30" rx="6" fill="#11161d" />
      <text x="46" y="37" textAnchor="middle" fill="#f8fafc" fontSize="10" fontWeight="600">
        {locale === 'uk' ? 'Тягач 4×' : 'Tractor 4×'}
      </text>

      <rect x="16" y="58" width="60" height="30" rx="6" fill="#11161d" />
      <text x="46" y="77" textAnchor="middle" fill="#f8fafc" fontSize="10" fontWeight="600">
        {locale === 'uk' ? 'Причіп 4×' : 'Trailer 4×'}
      </text>

      {/* Wireless arcs converging directly to Cab Unit */}
      <path d="M 86 33 Q 116 33 136 50" fill="none" stroke="#c2410c" strokeWidth="2" strokeDasharray="3 3" />
      <path d="M 86 73 Q 116 73 136 56" fill="none" stroke="#ea580c" strokeWidth="2" strokeDasharray="3 3" />

      <rect x="144" y="34" width="80" height="38" rx="7" fill="#11161d" stroke="#c2410c" strokeWidth="2" />
      <text x="184" y="57" textAnchor="middle" fill="#fdba74" fontSize="10.5" fontWeight="600">
        {locale === 'uk' ? 'Кабіна · 1 SIM' : 'Cab · 1 SIM'}
      </text>

      <text x="120" y="108" textAnchor="middle" fill="#475261" fontSize="10.5" fontWeight="600">
        {locale === 'uk' ? 'Напряму в кабіну · без кабелів на зчіпці' : 'Direct to cab · no hitch cables'}
      </text>
    </svg>
  );
}
