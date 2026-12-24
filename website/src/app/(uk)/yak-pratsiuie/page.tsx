import Link from 'next/link';
import {
  buildBreadcrumbJsonLd,
  buildPageMetadata,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { RenderFigure } from '@/components/RenderFigure';
import { KitVisuals } from '@/components/KitVisuals';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/yak-pratsiuie/',
  title: 'Як працює контроль гальм і ступиць',
  description:
    'Як WheelGuard стежить за гальмами й ступицями в дорозі: сигнал водію на екрані 3,5″, сповіщення диспетчера, без батарейок у колесах.',
});

export default function HowItWorksUkPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Головна', path: '/' },
          { name: 'Як працює WheelGuard', path: '/yak-pratsiuie/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Як працює' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Як працює контроль гальм, коліс і підшипників у WheelGuard
        </h1>
        <p className="mt-4 max-w-[64ch] text-base leading-relaxed text-ink-secondary sm:text-lg">
          <strong className="font-semibold text-ink">WheelGuard</strong> автоматично відстежує стан колісних вузлів тягача та напівпричепа протягом усього рейсу. Власний алгоритм розпізнає реальну несправність на ранній стадії й відсіює хибні тривоги, а водій і диспетчер отримують зрозумілий сигнал із точною позицією колеса.
        </p>
      </header>

      <section aria-labelledby="interactive-schema-heading" className="mt-10">
        <h2 id="interactive-schema-heading" className="mb-4 text-2xl font-semibold tracking-tight text-ink">
          Інтерактивний огляд дорожніх сценаріїв
        </h2>
        <WheelGuardSchematic locale="uk" />
      </section>

      <section aria-labelledby="zoom-render-heading" className="mt-14 grid items-center gap-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <RenderFigure
            image="module"
            locale="uk"
            alt="Герметичний бортовий блок WheelGuard, закріплений на рамі"
            caption="Захищене встановлення бортового обладнання WheelGuard на рамі зі штатним живленням 24 В."
          />
        </div>
        <div className="lg:col-span-5">
          <h2 id="zoom-render-heading" className="text-2xl font-semibold tracking-tight text-ink">
            Спроєктовано так, щоб не створювати клопоту механікам і водіям
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            Колісні вузли вантажівки щодня працюють під впливом бруду, солі, води та перепадів температур. Системи з батарейками в колесах потребують регулярного обслуговування, часто розряджаються взимку та заважають під час шиномонтажу.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            У WheelGuard основне обладнання захищене на рамі та живиться від штатної бортової мережі 24 В. Водночас причіп і кабіна працюють без жодних додаткових кабелів, тому перечеплення напівпричепа не вимагає від водія жодних дій. Докладніше у статті про{' '}
            <Link href="/statti/kontrol-koles-prychipa-koli-tiagachi-zminiuiutsia/" className="font-semibold text-accent-text underline">
              контроль коліс причепа при зміні тягачів
            </Link>
            .
          </p>
        </div>
      </section>

      <section aria-labelledby="workflow-heading" className="mt-14">
        <h2 id="workflow-heading" className="text-2xl font-semibold tracking-tight text-ink">
          Чотири кроки від виявлення проблеми до безпечної зупинки
        </h2>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {[
            {
              step: '01',
              title: 'Безперервний контроль у рейсі',
              body: 'Система постійно відстежує стан гальмівних і ступичних вузлів тягача та причепа, не залежачи від зупинок, погоди чи людського фактора.',
            },
            {
              step: '02',
              title: 'Відсіювання хибних тривог',
              body: 'Власний інтелектуальний алгоритм WheelGuard відрізняє робочий нагрів на затяжному спуску від аварійного перегріву супорта чи зносу підшипника — водія не турбують зайві спрацювання.',
            },
            {
              step: '03',
              title: 'Точний сигнал на 3.5″ екрані в кабіні',
              body: 'При виявленні загрози спрацьовує гучний звуковий сигнал, а на дисплеї одразу підсвічується конкретне колесо тягача або напівпричепа, щоб водій встиг безпечно зупинитися.',
            },
            {
              step: '04',
              title: 'Сповіщення диспетчера з координатами',
              body: 'Через одну SIM-картку в кабіні система надсилає диспетчеру автопарку повідомлення з позицією проблемного колеса та геолокацією, щоб завчасно скоординувати сервіс і уникнути зриву доставки.',
            },
          ].map((card) => (
            <article key={card.step} className="surface-card rounded-2xl p-6">
              <span className="tabular-nums text-xs font-semibold text-accent-text">Крок {card.step}</span>
              <h3 className="mt-1.5 text-lg font-semibold text-ink">{card.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-ink-secondary">{card.body}</p>
            </article>
          ))}
        </div>
        <p className="mt-5 max-w-[68ch] text-sm leading-relaxed text-ink-secondary sm:text-base">
          Два випадки розібрано окремо:{' '}
          <Link href="/statti/perehriv-halm-na-spuskakh-iak-vidriznyty-normu-vid-avarii/" className="font-semibold text-accent-text underline">
            як відрізнити нагрів на спуску від несправності
          </Link>{' '}
          та{' '}
          <Link href="/statti/pidklynyv-suport-na-furi-symptomy-i-dii-vodiia/" className="font-semibold text-accent-text underline">
            чому водій не відчуває підклиненого супорта
          </Link>
          .
        </p>
      </section>

      <section aria-labelledby="components-heading" className="mt-14">
        <h2 id="components-heading" className="mb-5 text-2xl font-semibold tracking-tight text-ink">
          Складові рішення на автопоїзд
        </h2>
        <KitVisuals locale="uk" />
      </section>

      <section className="mt-14 surface-card rounded-none p-6 sm:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl">
            <h2 className="text-xl font-semibold text-ink">
              Маєте нестандартну схему осей або кілька причепів на один тягач?
            </h2>
            <p className="mt-2 text-sm text-ink-secondary">
              Підберемо конфігурацію під ваш склад автопарку й підготуємо комерційну пропозицію. Також перегляньте{' '}
              <Link href="/porivniannia/" className="font-semibold text-accent-text underline">
                порівняння з TPMS та іншими підходами
              </Link>{' '}
              або{' '}
              <Link href="/pytannia/" className="font-semibold text-accent-text underline">
                відповіді на часті питання
              </Link>
              .
            </p>
          </div>
          <Link
            href="/kontakty/"
            className="pressable inline-flex min-h-12 shrink-0 items-center gap-2 border-[1.5px] border-ink bg-ink ps-5 pe-4 text-[15px] font-bold text-white hover:bg-ink-hover"
          >
            <span>Отримати прорахунок</span>
            <ArrowRightIcon size={16} />
          </Link>
        </div>
        <div className="mt-5 border-t border-ink/8 pt-5">
          <ContactActions locale="uk" compact />
        </div>
      </section>
    </div>
  );
}
