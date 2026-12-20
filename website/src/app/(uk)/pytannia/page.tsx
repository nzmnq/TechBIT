import Link from 'next/link';
import { buildBreadcrumbJsonLd, buildFaqJsonLd, buildPageMetadata } from '@/lib/seo';
import { FAQ_UK } from '@/lib/faq-data';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { FaqList } from '@/components/FaqList';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/pytannia/',
  title: 'Часті питання про WheelGuard (FAQ)',
  description:
    'Відповіді на практичні питання перевізників і механіків про WheelGuard: кількість модулів, підйомна вісь, перечеплення напівпричепів, живлення, 1 SIM-картка та ціна за запитом.',
});

export default function FaqPage() {
  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Головна', path: '/' },
            { name: 'Часті питання', path: '/pytannia/' },
          ]),
          buildFaqJsonLd(FAQ_UK),
        ]}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Часті питання' }]} />

      <header>
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Відповіді інженерів TechBIT
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Часті питання про систему контролю коліс WheelGuard
        </h1>
        <p className="mt-3 text-base leading-relaxed text-[#3F4B5B]">
          Зібрали ключові технічні та комерційні питання, які найчастіше ставлять власники автопарків, механіки й логісти перед встановленням системи.
        </p>
      </header>

      <section className="mt-8">
        <FaqList items={FAQ_UK} />
      </section>

      <section className="mt-12 surface-card rounded-[20px] p-6 sm:p-8">
        <h2 className="text-xl font-semibold text-[#11161C]">Не знайшли відповідь на своє питання?</h2>
        <p className="mt-2 text-sm text-[#3F4B5B]">
          Напишіть або зателефонуйте нам напряму, або перегляньте{' '}
          <Link href="/yak-pratsiuie/" className="font-semibold text-[#B84309] underline">
            інтерактивну схему WheelGuard
          </Link>{' '}
          та{' '}
          <Link href="/statti/" className="font-semibold text-[#B84309] underline">
            технічні статті
          </Link>
          .
        </p>
        <div className="mt-5">
          <ContactActions locale="uk" />
        </div>
      </section>
    </div>
  );
}
