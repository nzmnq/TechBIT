import type { Locale } from '@/lib/site-config';
import { CpuFrameIcon, DisplayUnitIcon, RadioIcon, ThermometerIcon } from './Icons';

/*
 * The kit as a bill of materials for one rig (tractor + semi-trailer), not a grid
 * of feature cards. Each part keeps the colour it has in the schematic and the
 * render legends: sensor orange, module blue, cab unit green, radio link sky.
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
  qty: string;
  qtyNote: string;
  title: string;
  description: string;
  specs: readonly string[];
}

const ITEMS: Record<Locale, readonly KitItem[]> = {
  uk: [
    {
      icon: ThermometerIcon,
      node: 'sensor',
      qty: '8',
      qtyNote: '4 на тягачі, 4 на причепі',
      title: 'Датчики на ступицях',
      description:
        'Захищені кабельні лінії від рамного модуля до ступиць. Одночасне вимірювання температури й вібрації виявляє і підклинювання гальмівного супорта, і знос підшипника.',
      specs: ['Пряме зчитування біля вузла', 'Стійкі до бруду, солі й води'],
    },
    {
      icon: CpuFrameIcon,
      node: 'module',
      qty: '2',
      qtyNote: '1 на тягач, 1 на напівпричіп',
      title: 'Рамні модулі',
      description:
        'Герметичний корпус кріпиться на раму. Один модуль обслуговує 2 осі (4 колеса) і живиться від бортової мережі 24 В.',
      specs: ['4 канали (2 пари коліс)', 'Живлення 24 В від рами/причепа', 'Без батарейок на ступицях'],
    },
    {
      icon: DisplayUnitIcon,
      node: 'cab',
      qty: '1',
      qtyNote: 'на тягач',
      title: 'Кабінний блок 3.5″',
      description:
        'Компактний екран на передній панелі з живленням USB 5 В. Керується поворотним енкодером і однією кнопкою, має гучний зумер, а 1 SIM-картка + GNSS передають тривоги диспетчеру.',
      specs: ['3.5″ дисплей + гучний зумер', 'Живлення USB 5 В у кабіні', '1 SIM + GNSS на весь автопоїзд'],
    },
    {
      icon: RadioIcon,
      node: 'link',
      qty: '—',
      qtyNote: 'вбудований у модулі',
      title: 'Бездротовий канал тягач–причіп',
      description:
        'Рамний модуль напівпричепа автоматично з’єднується з кабінним блоком під час зчеплення. Водієві не потрібно тягнути додатковий кабель або налаштовувати причіп вручну.',
      specs: ['Без додаткового роз’єму в кабіну', 'Авторозпізнавання причепа', 'Сигнал при втраті зв’язку'],
    },
  ],
  en: [
    {
      icon: ThermometerIcon,
      node: 'sensor',
      qty: '8',
      qtyNote: '4 on the tractor, 4 on the trailer',
      title: 'Hub sensors',
      description:
        'Armored sensor lines run from the frame module to the wheel ends. Simultaneous temperature and vibration tracking catches both sticking calipers and deteriorating hub bearings.',
      specs: ['Direct wheel-end measurement', 'Built for mud, road salt, and spray', 'Explicit open-cable fault alert'],
    },
    {
      icon: CpuFrameIcon,
      node: 'module',
      qty: '2',
      qtyNote: '1 per tractor, 1 per semi-trailer',
      title: 'Frame modules',
      description:
        'A sealed chassis-mounted module serves 2 full axles (4 wheels) from standard 24V vehicle or trailer power.',
      specs: ['4 wheel channels (2 axle pairs)', '24V chassis / trailer power', 'Zero coin-cell batteries on hubs'],
    },
    {
      icon: DisplayUnitIcon,
      node: 'cab',
      qty: '1',
      qtyNote: 'per tractor',
      title: '3.5″ cab unit',
      description:
        'Mounted in the cab on USB 5V power with a 3.5-inch display, rotary knob, single button, audible buzzer, and one SIM + GNSS uplink for dispatcher alerts.',
      specs: ['3.5″ screen + audible buzzer', 'Simple USB 5V cab power', 'Single SIM + GNSS per rig'],
    },
    {
      icon: RadioIcon,
      node: 'link',
      qty: '—',
      qtyNote: 'built into the modules',
      title: 'Wireless tractor–trailer link',
      description:
        'When a tractor couples to another equipped semi-trailer, the cab unit recognizes the trailer module over a dedicated wireless link — no extra plug or manual pairing.',
      specs: ['No extra umbilical plug', 'Hands-free trailer handoff', 'Explicit link-loss warning'],
    },
  ],
};

const HEAD: Record<Locale, { qty: string; part: string; specs: string }> = {
  uk: { qty: 'К-сть', part: 'Компонент', specs: 'Характеристики' },
  en: { qty: 'Qty', part: 'Component', specs: 'Characteristics' },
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
          <span>{head.qty}</span>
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
                  <span className="font-mono text-3xl font-bold leading-none tabular-nums text-ink">
                    {item.qty !== '—' && <span className="text-xl text-ink-muted">×</span>}
                    {item.qty}
                  </span>
                  <span className="text-xs leading-snug text-ink-muted">{item.qtyNote}</span>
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
