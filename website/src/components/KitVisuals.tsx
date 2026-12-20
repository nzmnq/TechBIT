import type { Locale } from '@/lib/site-config';
import { CpuFrameIcon, DisplayUnitIcon, RadioIcon, ThermometerIcon } from './Icons';

/*
 * Commercial overview of what makes up a WheelGuard installation per rig.
 * Each row keeps its node colour across the schematic, render legends, and table.
 */
const NODE_STYLES = {
  module: { icon: 'text-node-module', rule: 'bg-node-module' },
  sensor: { icon: 'text-node-sensor', rule: 'bg-accent' },
  cab: { icon: 'text-node-cab', rule: 'bg-node-cab' },
  link: { icon: 'text-node-link', rule: 'bg-node-link' },
} as const;

type Node = keyof typeof NODE_STYLES;

interface KitItem {
  icon: typeof CpuFrameIcon;
  node: Node;
  scope: string;
  scopeNote: string;
  title: string;
  description: string;
  specs: readonly string[];
}

const ITEMS: Record<Locale, readonly KitItem[]> = {
  uk: [
    {
      icon: ThermometerIcon,
      node: 'sensor',
      scope: 'Колеса',
      scopeNote: 'тягач і причіп',
      title: 'Контроль гальм і ступиць',
      description:
        'Компактні вузли контролю фіксують ранні ознаки перегріву гальмівного супорта та зносу підшипника ступиці без втручання в шину.',
      specs: ['Не заважає шиномонтажу', 'Стійкі до бруду, солі й води', 'Без батарейок у колесах'],
    },
    {
      icon: CpuFrameIcon,
      node: 'module',
      scope: 'Рама',
      scopeNote: 'живлення 24 В',
      title: 'Герметичний бортовий блок',
      description:
        'Встановлюється у захищеній зоні на рамі тягача й напівпричепа та живиться від штатної бортової мережі 24 В.',
      specs: ['Захищений промисловий корпус', 'Штатне живлення 24 В', 'Мінімум обслуговування на СТО'],
    },
    {
      icon: DisplayUnitIcon,
      node: 'cab',
      scope: 'Кабіна',
      scopeNote: 'дисплей 3.5″',
      title: 'Дисплей водія та зв’язок із диспетчером',
      description:
        'Компактний 3.5″ екран на панелі приладів із гучним звуковим сигналом показує точну позицію проблемного колеса, а 1 SIM + GNSS передає сповіщення диспетчеру.',
      specs: ['Зрозуміла індикація в кабіні', 'Просте живлення USB 5 В', 'Лише 1 SIM + GNSS на весь автопоїзд'],
    },
    {
      icon: RadioIcon,
      node: 'link',
      scope: 'Зчеплення',
      scopeNote: 'без кабелів',
      title: 'Автоматичне підхоплення причепа',
      description:
        'При зчепленні тягача з будь-яким оснащеним напівпричепом система підключає його автоматично — без додаткових кабелів і ручних налаштувань водія.',
      specs: ['Без додаткового роз’єму в кабіну', 'Авторозпізнавання причепа', 'Чесний статус підключення'],
    },
  ],
  en: [
    {
      icon: ThermometerIcon,
      node: 'sensor',
      scope: 'Wheels',
      scopeNote: 'tractor & trailer',
      title: 'Brake & hub monitoring',
      description:
        'Compact wheel-end monitoring detects early signs of sticking brake calipers and deteriorating hub bearings without touching the tire cavity.',
      specs: ['Zero interference with tire service', 'Built for mud, road salt, and spray', 'No batteries inside wheels'],
    },
    {
      icon: CpuFrameIcon,
      node: 'module',
      scope: 'Chassis',
      scopeNote: '24V vehicle power',
      title: 'Sealed onboard unit',
      description:
        'Mounted in a protected zone on the tractor and semi-trailer frame and powered from standard 24V vehicle electrical systems.',
      specs: ['Sealed industrial enclosure', 'Standard 24V power', 'Low workshop maintenance'],
    },
    {
      icon: DisplayUnitIcon,
      node: 'cab',
      scope: 'Cab',
      scopeNote: '3.5″ display',
      title: 'Driver display & dispatch alerts',
      description:
        'A clear 3.5″ cab display with an audible alert highlights the exact affected wheel, while one SIM + GNSS uplink notifies the fleet dispatcher.',
      specs: ['Clear wheel-position warning', 'Simple USB 5V cab power', 'Single SIM + GNSS per rig'],
    },
    {
      icon: RadioIcon,
      node: 'link',
      scope: 'Coupling',
      scopeNote: 'cable-free',
      title: 'Automatic trailer handoff',
      description:
        'When a tractor couples to any equipped semi-trailer, monitoring connects automatically over wireless — no extra trailer cables or manual pairing.',
      specs: ['No extra umbilical plug', 'Hands-free trailer swaps', 'Clear connection status'],
    },
  ],
};

const HEAD: Record<Locale, { scope: string; part: string; specs: string }> = {
  uk: { scope: 'Зона', part: 'Складова рішення', specs: 'Переваги для парку' },
  en: { scope: 'Zone', part: 'Solution element', specs: 'Fleet benefits' },
};

const ROW_GRID = 'md:grid-cols-[8.5rem_minmax(0,1fr)_minmax(0,17rem)] md:gap-8';

export function KitVisuals({ locale, title }: { locale: Locale; title?: string }) {
  const items = ITEMS[locale];
  const head = HEAD[locale];

  return (
    <div>
      {title && <p className="ds-table-title mb-2">{title}</p>}
      <div className="border-t-2 border-ink">
        <div
          className={`hidden bg-band px-4 py-2.5 text-xs font-bold uppercase tracking-[0.04em] text-ink md:grid ${ROW_GRID}`}
          aria-hidden="true"
        >
          <span>{head.scope}</span>
          <span>{head.part}</span>
          <span>{head.specs}</span>
        </div>
        <ol>
          {items.map((item) => {
            const Icon = item.icon;
            const style = NODE_STYLES[item.node];
            return (
              <li key={item.title} className={`grid gap-3 border-b border-hair px-4 py-5 ${ROW_GRID}`}>
                <div className="flex items-baseline gap-3 md:flex-col md:gap-1">
                  <span className="font-mono text-lg font-bold leading-none text-ink">
                    {item.scope}
                  </span>
                  <span className="text-xs leading-snug text-ink-muted">{item.scopeNote}</span>
                </div>

                <div>
                  <h3 className="flex items-center gap-2 text-lg font-bold tracking-tight text-ink">
                    <Icon size={18} weight="semibold" className={`shrink-0 ${style.icon}`} />
                    {item.title}
                  </h3>
                  <p className="mt-1.5 max-w-[62ch] text-sm leading-relaxed text-ink-secondary">{item.description}</p>
                </div>

                <ul className="space-y-1.5 text-sm text-ink md:pt-1">
                  {item.specs.map((spec) => (
                    <li key={spec} className="flex items-start gap-2.5">
                      <span className={`mt-[0.45rem] h-1.5 w-1.5 shrink-0 ${style.rule}`} aria-hidden="true" />
                      <span>{spec}</span>
                    </li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
