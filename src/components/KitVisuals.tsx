import type { Locale } from '@/lib/site-config';

export function AxleSensorIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема датчика температури й вібрації на осі'
          : 'Axle temperature and vibration sensor diagram'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      <line x1="28" y1="60" x2="212" y2="60" stroke="#64748b" strokeWidth="6" strokeLinecap="round" />
      <rect x="20" y="32" width="24" height="56" rx="6" fill="#1e293b" />
      <rect x="196" y="32" width="24" height="56" rx="6" fill="#1e293b" />
      <rect x="94" y="42" width="52" height="36" rx="7" fill="#11161d" stroke="#c2410c" strokeWidth="2.2" />
      <circle cx="120" cy="60" r="6" fill="#ea580c" />
      <path d="M74 44 L86 52 M74 76 L86 68" stroke="#c2410c" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M166 44 L154 52 M166 76 L154 68" stroke="#c2410c" strokeWidth="1.8" strokeLinecap="round" />
      <text x="120" y="106" textAnchor="middle" fill="#475261" fontSize="11" fontWeight="600">
        {locale === 'uk' ? '5 осей · ліве і праве колесо' : '5 axles · left and right wheel'}
      </text>
    </svg>
  );
}

export function CabScreenIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема екрана сповіщення водія в кабіні'
          : 'In-cab driver alert screen diagram'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      <rect x="52" y="16" width="136" height="78" rx="10" fill="#11161d" stroke="#334155" strokeWidth="2" />
      <rect x="62" y="26" width="116" height="58" rx="6" fill="#1a2432" />
      <circle cx="78" cy="44" r="5" fill="#ef4444" />
      <rect x="90" y="40" width="76" height="8" rx="3" fill="#fdba74" />
      <rect x="74" y="58" width="92" height="6" rx="2.5" fill="#94a3b8" />
      <rect x="74" y="70" width="60" height="6" rx="2.5" fill="#64748b" />
      <text x="120" y="110" textAnchor="middle" fill="#475261" fontSize="11" fontWeight="600">
        {locale === 'uk' ? 'Екран у кабіні · вісь і сторона' : 'In-cab display · axle and side'}
      </text>
    </svg>
  );
}

export function WirelessBridgeIllustration({ locale }: { locale: Locale }) {
  return (
    <svg
      viewBox="0 0 240 120"
      role="img"
      aria-label={
        locale === 'uk'
          ? 'Схема бездротового зв’язку між причепом і тягачем'
          : 'Wireless trailer-to-tractor link diagram'
      }
      className="h-28 w-full rounded-lg border border-[#e2dfd7] bg-[#f8f7f4]"
    >
      <rect x="24" y="34" width="62" height="44" rx="8" fill="#11161d" />
      <rect x="154" y="34" width="62" height="44" rx="8" fill="#11161d" />
      <text x="55" y="60" textAnchor="middle" fill="#f8fafc" fontSize="11" fontWeight="600">
        {locale === 'uk' ? 'Тягач' : 'Tractor'}
      </text>
      <text x="185" y="60" textAnchor="middle" fill="#f8fafc" fontSize="11" fontWeight="600">
        {locale === 'uk' ? 'Причіп' : 'Trailer'}
      </text>
      <path d="M102 45 Q120 33 138 45" fill="none" stroke="#c2410c" strokeWidth="2.2" strokeLinecap="round" />
      <path d="M108 55 Q120 47 132 55" fill="none" stroke="#ea580c" strokeWidth="2.2" strokeLinecap="round" />
      <path d="M102 67 Q120 79 138 67" fill="none" stroke="#c2410c" strokeWidth="2.2" strokeLinecap="round" />
      <text x="120" y="106" textAnchor="middle" fill="#475261" fontSize="11" fontWeight="600">
        {locale === 'uk' ? 'Без додаткових дротів при перечіплюванні' : 'No extra cables on trailer swap'}
      </text>
    </svg>
  );
}
