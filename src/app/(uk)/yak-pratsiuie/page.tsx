import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd, getProductJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { TruckSchematicSvg } from '@/components/TruckSchematicSvg';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/yak-pratsiuie/',
  title: `Як працює ${SITE_CONFIG.productName.uk} — один модуль на 4 колеса і прилад у кабіні`,
  description:
    'Принцип роботи системи контролю гальм і коліс: один захищений модуль на рамі контролює чотири колеса (дві пари), порівнює ліве з правим і передає дані напряму на екран 3,5" у кабіні.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Як працює', path: '/yak-pratsiuie/' },
];

export default function HowItWorksUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      <JsonLd data={getProductJsonLd('uk')} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Принцип роботи · 1 модуль = 4 колеса
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Як працює система контролю гальм і коліс на тягачі та причепі
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            {SITE_CONFIG.canonicalDescription.uk} Замість десятка розрізнених блоків на осях і перекидних дротів на зчіпці весь автопоїзд обслуговують лише три елементи: два однакові рамні модулі (по одному на тягач і причіп) та один прилад у кабіні.
          </p>
        </header>

        <div className="mt-8">
          <TruckSchematicSvg
            locale="uk"
            caption="Один модуль на рамі тягача (4 колеса), один модуль на рамі напівпричепа (4 колеса двох робочих осей), прямий бездротовий зв’язок і прилад 3,5&quot; у кабіні."
          />
        </div>

        <div className="mt-12 space-y-8">
          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Чому один модуль на рамі обслуговує чотири колеса (дві пари)?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Один захищений модуль ставиться на раму між двома осями й приймає сигнали від чотирьох виносних датчиків біля коліс — по два на кожну вісь.
              </strong>{' '}
              Не потрібно прокладати між-осьові кабельні шини або тримати електроніку під ударами каміння й солі прямо на кожній балці.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Модуль на тягачі і модуль на причепі повністю однакові за конструкцією й працюють від бортової мережі 12/24 В. На стандартній зчіпці один модуль перекриває чотири колеса тягача, а другий — чотири колеса двох робочих осей напівпричепа (без датчиків на підйомній осі).
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Що вимірюється біля кожного колеса і чому порівнюється ліве з правим?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Біля кожного з чотирьох коліс система безперервно вимірює температуру в зоні ступиці й гальм та характер вібрації, а модуль одразу порівнює ліве й праве колесо в кожній парі.
              </strong>{' '}
              Обидві сторони однієї осі їдуть по тій самій дорозі, у ту саму погоду й під тим самим вантажем.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Під час довгого гальмування на спуску рівномірно гріються обидва колеса осі, тому парне порівняння не має викликати хибну тривогу. Натомість коли клинить супорт або зношується підшипник однієї ступиці, різниця між лівим і правим колесом швидко стає помітною.
            </p>
            <p className="mt-3 text-sm">
              <Link
                href="/statti/chomu-riznytsia-mizh-livym-i-pravym-kolesom-vazhyt-bilshe/"
                className="inline-flex items-center gap-1.5 font-semibold text-[#c2410c] hover:text-[#9a3412]"
              >
                <span>Детальніше в статті про різницю між лівим і правим колесом</span>
                <ArrowRightIcon className="h-4 w-4 shrink-0" />
              </Link>
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Як причіп і тягач зв’язуються з кабіною без додаткових дротів?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Обидва рамні модулі передають стан коліс і тривоги бездротовим каналом напряму на прилад у кабіні — без перекидного кабелю на зчіпці й без окремого шлюзу на причепі.
              </strong>{' '}
              У нормальному режимі модулі регулярно оновлюють стан, а при перегріві чи аномальній вібрації надсилають тривогу одразу.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Якщо в парку тягачі змінюють напівпричепи, водієві не потрібно нічого перепідключати під рамою — достатньо обрати потрібний причіп на екрані в кабіні. Якщо зв’язок із будь-яким модулем обірвався, система показує окремий статус «немає зв’язку», а не приховує проблему.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Що бачить водій на приладі в кабіні та як ним керує?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                У кабіні на панелі стоїть компактний прилад із екраном 3,5&quot;, великою поворотною ручкою, кнопкою та звуковим сповіщувачем, який живиться від звичайної USB-зарядки 5 В.
              </strong>{' '}
              На екрані видно стан усіх восьми коліс, конкретне проблемне колесо або втрату зв’язку з модулем.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Керування зроблене під реальну кабіну без сенсорного екрана, у який важко влучити на ходу: натискання поворотної ручки підтверджує тривогу («почув») і вимикає звук, обертання перемикає екрани й регулює яскравість, а окрема кнопка слугує для повернення назад і самоперевірки.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Що записується і як дані потрапляють власнику?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Кожен модуль на рамі автономно зберігає докладний журнал вимірювань на власну карту пам’яті, а кабінний прилад передає тривоги, стан зв’язку й координати власнику через одну спільну SIM-картку на автопоїзд.
              </strong>
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Навіть якщо на ділянці траси тимчасово немає мобільного зв’язку, екран у кабіні продовжує попереджати водія, а події стають у чергу й надсилаються після відновлення покриття. Якщо ж причіп поїхав із чужим тягачем без кабінного приладу, його модуль продовжує писати дані на свою карту пам’яті для подальшого огляду в гаражі.
            </p>
          </section>
        </div>

        <section className="mt-12 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white sm:text-2xl">
            Маєте запитання щодо ваших тягачів або причепів?
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            Зателефонуйте або напишіть у месенджер — відповідає {SITE_CONFIG.contact.personName.uk}. Розкажемо про розміщення модулів і порахуємо комплектацію під ваш парк.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement="how_it_works_uk" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
