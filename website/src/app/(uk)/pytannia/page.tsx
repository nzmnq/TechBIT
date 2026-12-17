import { buildMetadata, getBreadcrumbJsonLd, getFaqJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { FAQ_ITEMS_UK } from '@/content/faq-uk';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { FaqList } from '@/components/FaqList';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/pytannia/',
  title: `Питання й відповіді про систему ${SITE_CONFIG.productName.uk}`,
  description:
    'Чесні відповіді на запитання перевізників: скільки модулів на зчіпку, хибні тривоги на спусках, перечіплювання причепа, живлення 12/24 В і USB 5 В, робота без покриття та обмеження системи.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Питання й відповіді', path: '/pytannia/' },
];

export default function FaqUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      <JsonLd data={getFaqJsonLd(FAQ_ITEMS_UK)} />

      <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Часті запитання
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Питання й відповіді про контроль гальм і коліс
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            Зібрали запитання, які власники автопарків і механіки ставлять найчастіше під час розмови, включно з чесним переліком того, чого система не робить.
          </p>
        </header>

        <section aria-label="Список питань і відповідей" className="mt-10">
          <FaqList items={FAQ_ITEMS_UK} headingLevel="h2" />
        </section>

        <section className="mt-12 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">
            Не знайшли відповідь на своє питання?
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            Зателефонуйте або напишіть у Viber чи Telegram — {SITE_CONFIG.contact.personName.uk} відповість по суті, без шаблонних скриптів.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement="faq_uk" tone="dark" showPhoneNumber />
          </div>
        </section>
      </div>
    </>
  );
}
