import type { Locale } from '@/lib/site-config';

interface ComparisonRow {
  criterionUk: string;
  criterionEn: string;
  wheelGuardUk: string;
  wheelGuardEn: string;
  manualUk: string;
  manualEn: string;
  tpmsUk: string;
  tpmsEn: string;
  thermalCapsUk: string;
  thermalCapsEn: string;
}

const ROWS: readonly ComparisonRow[] = [
  {
    criterionUk: 'Що саме контролює',
    criterionEn: 'What it monitors',
    wheelGuardUk: 'Стан гальм, ступиць і підшипників безперервно під час руху',
    wheelGuardEn: 'Continuous brake, hub, and wheel-bearing condition while driving',
    manualUk: 'Вибірковий дотик/пірометр лише на зупинках',
    manualEn: 'Spot check by hand or IR gun at stops only',
    tpmsUk: 'Тиск і температура повітря всередині шини',
    tpmsEn: 'Air pressure and air temperature inside tire cavity',
    thermalCapsUk: 'Зміна кольору ковпачка на гайці після досягнення порогу',
    thermalCapsEn: 'Visual color change on lug nut indicator after threshold',
  },
  {
    criterionUk: 'Коли виявляє підклинений супорт або підшипник',
    criterionEn: 'Detection timing for seized caliper / bearing',
    wheelGuardUk: 'На ранній стадії розвитку несправності ще до появи диму чи руйнування вузла',
    wheelGuardEn: 'Early stage of fault development before smoke or hub damage',
    manualUk: 'Коли водій зупинився (часто вже після диму або руйнування)',
    manualEn: 'Only after stopping — often too late',
    tpmsUk: 'Із суттєвим запізненням: тепло має пройти через диск і нагріти повітря в шині',
    tpmsEn: 'Delayed: heat must travel through rim into tire air volume',
    thermalCapsUk: 'Лише під час візуального обходу на стоянці',
    thermalCapsEn: 'Only during a walk-around inspection while parked',
  },
  {
    criterionUk: 'Відсіювання хибних тривог на затяжних спусках',
    criterionEn: 'Handling long downhill braking',
    wheelGuardUk: 'Так — власний алгоритм відрізняє робоче гальмування від реальної поломки',
    wheelGuardEn: 'Yes — proprietary algorithm separates normal braking load from real faults',
    manualUk: 'Залежить від досвіду водія',
    manualEn: 'Depends on driver judgment',
    tpmsUk: 'Фіксований поріг без спеціалізованого контролю гальмівного вузла',
    tpmsEn: 'Fixed threshold without dedicated brake/hub fault filtering',
    thermalCapsUk: 'Одноразове спрацьовування за фіксованим порогом',
    thermalCapsEn: 'One-time fixed threshold trigger',
  },
  {
    criterionUk: 'Робота зі змінними напівпричепами',
    criterionEn: 'Swappable semi-trailers',
    wheelGuardUk: 'Автоматичне підключення оснащеного причепа при зчепленні без додаткового кабелю',
    wheelGuardEn: 'Automatic wireless trailer recognition on coupling, no extra cable',
    manualUk: 'Потребує огляду кожного причепа вручну',
    manualEn: 'Requires manual check on every trailer',
    tpmsUk: 'Часто потребує ручної переприв’язки або додаткового налаштування',
    tpmsEn: 'Often needs manual re-learning or extra setup',
    thermalCapsUk: 'Пасивна накладка залишається на колесі, в кабіну сигнал не передає',
    thermalCapsEn: 'Passive cap stays on wheel, sends zero signal to cab',
  },
  {
    criterionUk: 'Сповіщення водія і диспетчера',
    criterionEn: 'Driver & dispatcher alerts',
    wheelGuardUk: '3.5″ дисплей + звуковий сигнал у кабіні з точною позицією колеса + 1 SIM/GNSS диспетчеру',
    wheelGuardEn: '3.5″ cab display + audible alert with exact wheel ID + 1 SIM/GNSS to dispatch',
    manualUk: 'Немає в русі',
    manualEn: 'None while driving',
    tpmsUk: 'Показ тиску в кабіні (залежно від моделі)',
    tpmsEn: 'Pressure readout in cab (varies by model)',
    thermalCapsUk: 'Немає — лише огляд зовні',
    thermalCapsEn: 'None — exterior visual inspection only',
  },
  {
    criterionUk: 'Живлення та обслуговування на колесах',
    criterionEn: 'Wheel-end power & maintenance',
    wheelGuardUk: 'Штатне живлення 24 В, жодних батарейок у колесах і перешкод на шиномонтажі',
    wheelGuardEn: 'Standard 24V vehicle power, zero wheel batteries, no tire-service risk',
    manualUk: 'Залежить від дисципліни на маршруті',
    manualEn: 'Relies on driver discipline',
    tpmsUk: 'Батарейки в колесах, ризик пошкодження під час шиномонтажу',
    tpmsEn: 'Batteries in wheels; vulnerable during tire service',
    thermalCapsUk: 'Потрібна заміна після кожного перегріву, забруднюються в дорозі',
    thermalCapsEn: 'Must be replaced after overheat; dirt obscures visual check',
  },
];

export function ComparisonTable({ locale }: { locale: Locale }) {
  const isUk = locale === 'uk';

  return (
    <div className="surface-card overflow-hidden rounded-2xl">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[740px] border-collapse text-left text-sm">
          <caption className="sr-only">
            {isUk
              ? 'Порівняння WheelGuard із ручним оглядом, шинною TPMS та термоіндикаторними накладками'
              : 'Comparison of WheelGuard versus manual checks, tire TPMS, and passive thermal lug caps'}
          </caption>
          <thead>
            <tr className="border-b border-ink/10 bg-surface-subtle text-xs font-semibold uppercase tracking-wide text-ink-secondary">
              <th scope="col" className="w-[22%] px-5 py-4">
                {isUk ? 'Критерій' : 'Criterion'}
              </th>
              <th scope="col" className="w-[26%] bg-ink px-5 py-4 text-white">
                WheelGuard (TechBIT)
              </th>
              <th scope="col" className="w-[17%] px-5 py-4">
                {isUk ? 'Ручний огляд / пірометр' : 'Manual / IR gun'}
              </th>
              <th scope="col" className="w-[18%] px-5 py-4">
                {isUk ? 'Шинна TPMS' : 'Tire TPMS'}
              </th>
              <th scope="col" className="w-[17%] px-5 py-4">
                {isUk ? 'Термоковпачки' : 'Thermal lug caps'}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/8">
            {ROWS.map((row) => (
              <tr key={row.criterionUk} className="align-top">
                <th scope="row" className="px-5 py-4 font-semibold text-ink">
                  {isUk ? row.criterionUk : row.criterionEn}
                </th>
                <td className="bg-[#FFF7ED] px-5 py-4 font-semibold text-ink">
                  {isUk ? row.wheelGuardUk : row.wheelGuardEn}
                </td>
                <td className="px-5 py-4 text-ink-secondary">
                  {isUk ? row.manualUk : row.manualEn}
                </td>
                <td className="px-5 py-4 text-ink-secondary">
                  {isUk ? row.tpmsUk : row.tpmsEn}
                </td>
                <td className="px-5 py-4 text-ink-secondary">
                  {isUk ? row.thermalCapsUk : row.thermalCapsEn}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
