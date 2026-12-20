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
    'Відповіді на практичні питання власників автопарків і механіків про WheelGuard: комплектація на тягачі й причепи, змінні напівпричепи, живлення без батарейок у колесах, 1 SIM-картка та ціна за запитом.',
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
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Часті питання про систему контролю коліс WheelGuard
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-secondary">
          Зібрали ключові практичні та комерційні питання, які найчастіше ставлять власники автопарків, головні механіки й логісти перед впровадженням системи.
        </p>
      </header>

      <section className="mt-8">
        <FaqList items={FAQ_UK} />
      </section>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-8">
        <h2 className="text-xl font-semibold text-ink">Не знайшли відповідь на своє питання?</h2>
        <p className="mt-2 text-sm text-ink-secondary">
          Напишіть або зателефонуйте нам напряму, або перегляньте{' '}
          <Link href="/yak-pratsiuie/" className="font-semibold text-accent-text underline">
            огляд роботи WheelGuard
          </Link>{' '}
          та{' '}
          <Link href="/statti/" className="font-semibold text-accent-text underline">
            практичні статті для автопарків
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
