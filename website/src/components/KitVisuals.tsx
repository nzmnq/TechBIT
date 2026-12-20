import type { Locale } from '@/lib/site-config';
import { CpuFrameIcon, DisplayUnitIcon, RadioIcon, ThermometerIcon } from './Icons';

export function KitVisuals({ locale }: { locale: Locale }) {
  const isUk = locale === 'uk';

  const items = isUk
    ? [
        {
          icon: CpuFrameIcon,
          badge: '1 модуль = 4 колеса',
          title: 'Рамний модуль тягача і причепа',
          description:
            'Герметичний корпус кріпиться на раму. Один модуль обслуговує одразу 2 осі (4 колеса) і живиться від бортової мережі 24 В. Окремий модуль ставиться на тягач і окремий — на кожен напівпричіп.',
          specs: ['4 канали (2 пари коліс)', 'Живлення 24 В від рами/причепа', 'Без батарейок на ступицях'],
        },
        {
          icon: ThermometerIcon,
          badge: 'Температура + вібрація',
          title: 'Колісні вузли контролю',
          description:
            'Чотири захищені кабельні лінії підводяться від рамного модуля до ступиць. Одночасне вимірювання температури й вібрації виявляє і підклинювання гальмівного супорта, і знос підшипника.',
          specs: ['Пряме зчитування біля вузла', 'Стійкі до бруду, солі й води', 'Виявлення обриву кабелю'],
        },
        {
          icon: DisplayUnitIcon,
          badge: 'Екран 3.5" у кабіні',
          title: 'Блок керування водія',
          description:
            'Компактний 3.5-дюймовий екран на передній панелі з живленням USB 5 В. Керується поворотним енкодером і однією кнопкою, має гучний зумер, а 1 SIM-картка + GNSS передають тривоги диспетчеру.',
          specs: ['3.5" дисплей + гучний зумер', 'Живлення USB 5 В у кабіні', '1 SIM + GNSS на весь автопоїзд'],
        },
        {
          icon: RadioIcon,
          badge: 'Автоматичне перечеплення',
          title: 'Бездротовий канал тягач–причіп',
          description:
            'Рамний модуль напівпричепа автоматично з’єднується з блоком у кабіні під час зчеплення. Водієві не потрібно тягнути додатковий кабель або налаштовувати причіп вручну.',
          specs: ['Без додаткового роз’єму в кабіну', 'Авторозпізнавання причепа', 'Сигнал при втраті зв’язку'],
        },
      ]
    : [
        {
          icon: CpuFrameIcon,
          badge: '1 module = 4 wheels',
          title: 'Tractor & Trailer Frame Modules',
          description:
            'A sealed chassis-mounted module serves 2 full axles (4 wheels) from standard 24V vehicle/trailer power. Install one module on the tractor frame and one on each semi-trailer.',
          specs: ['4 wheel channels (2 axle pairs)', '24V chassis / trailer lighting power', 'Zero coin-cell batteries on hubs'],
        },
        {
          icon: ThermometerIcon,
          badge: 'Temp + vibration',
          title: 'Wheel-End Sensor Lines',
          description:
            'Four armored sensor lines run from the frame module to the wheel ends. Simultaneous temperature and vibration tracking catches both sticking calipers and deteriorating hub bearings.',
          specs: ['Direct wheel-end measurement', 'Built for mud, road salt, and spray', 'Explicit open-cable fault alert'],
        },
        {
          icon: DisplayUnitIcon,
          badge: '3.5" cab display',
          title: 'Driver Cab Display Unit',
          description:
            'Mounted in the cab on USB 5V power with a bright 3.5-inch display, rotary knob, single button, audible buzzer, and one SIM + GNSS uplink for fleet dispatcher alerts.',
          specs: ['3.5" screen + audible buzzer', 'Simple USB 5V cab power', 'Single SIM + GNSS per rig'],
        },
        {
          icon: RadioIcon,
          badge: 'Automatic trailer swap',
          title: 'Wireless Tractor–Trailer Link',
          description:
            'When a tractor couples to another equipped semi-trailer, the cab unit automatically recognizes the trailer module over a dedicated wireless link — no extra plug or manual pairing.',
          specs: ['No extra umbilical plug', 'Hands-free trailer handoff', 'Explicit link-loss warning'],
        },
      ];

  return (
    <div className="grid gap-4 md:grid-cols-2">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <article
            key={item.title}
            className="surface-card surface-card-interactive flex flex-col rounded-2xl p-6"
          >
            <div className="flex items-center justify-between gap-3">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#EA580C]/10 text-[#B84309]">
                <Icon size={20} weight="semibold" />
              </span>
              <span className="rounded-lg bg-[#F1F4F8] px-2.5 py-1 text-xs font-semibold text-[#3F4B5B]">
                {item.badge}
              </span>
            </div>
            <h3 className="mt-4 text-lg font-semibold tracking-tight text-[#11161C]">
              {item.title}
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">
              {item.description}
            </p>
            <ul className="mt-4 space-y-1.5 border-t border-[#11161C]/8 pt-3.5 text-xs font-semibold text-[#11161C]">
              {item.specs.map((spec) => (
                <li key={spec} className="flex items-center gap-2">
                  <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#EA580C]" aria-hidden="true" />
                  <span>{spec}</span>
                </li>
              ))}
            </ul>
          </article>
        );
      })}
    </div>
  );
}
