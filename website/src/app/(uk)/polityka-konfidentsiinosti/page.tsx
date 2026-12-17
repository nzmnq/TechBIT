import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/polityka-konfidentsiinosti/',
  title: 'Політика конфіденційності',
  description: `Політика конфіденційності сайту ${SITE_CONFIG.productName.uk} (${SITE_CONFIG.teamName}): без файлів cookie, без форм збору даних і без передачі даних третім особам.`,
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Політика конфіденційності', path: '/polityka-konfidentsiinosti/' },
];

export default function PrivacyPolicyUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <article className="surface-card rounded-2xl p-6 sm:p-10">
          <h1 className="text-3xl font-semibold tracking-tight text-[#141920]">
            Політика конфіденційності
          </h1>
          <p className="mt-2 text-sm text-[#5d6878]">
            Оновлено:{' '}
            <time dateTime={SITE_CONFIG.publishedDate}>5 грудня 2026 року</time>
          </p>

          <div className="article-prose mt-8">
            <h2>1. Які дані ми збираємо на сайті</h2>
            <p>
              Цей сайт є статичним інформаційним ресурсом команди {SITE_CONFIG.teamName} (Львів, Україна). На сайті немає форм заявок, реєстрації, особистого кабінету та серверної бази даних відвідувачів.
            </p>
            <p>
              Ми не зберігаємо імена, телефони чи інші персональні дані відвідувачів на сервері сайту.
            </p>

            <h2>2. Файли cookie та аналітика</h2>
            <p>
              Сайт не встановлює рекламних або трекінгових файлів cookie і не відстежує користувачів між іншими сайтами. Для розуміння відвідуваності сторінок і кількості натискань на кнопки зв’язку використовується лише знеособлена статистика без файлів cookie.
            </p>

            <h2>3. Дзвінки, месенджери та електронна пошта</h2>
            <p>
              Коли ви самостійно телефонуєте за вказаним номером, переходите у Viber або Telegram чи надсилаєте лист на електронну пошту{' '}
              <a href={`mailto:${SITE_CONFIG.contact.email}`}>{SITE_CONFIG.contact.email}</a>, ви передаєте контактні дані напряму команді {SITE_CONFIG.teamName} для відповіді на ваш запит. Ми не передаємо ці контакти стороннім компаніям і не використовуємо їх для рекламних розсилок.
            </p>

            <h2>4. Контакт щодо конфіденційності</h2>
            <p>
              З усіх питань щодо цієї політики звертайтеся на електронну пошту{' '}
              <a href={`mailto:${SITE_CONFIG.contact.email}`}>{SITE_CONFIG.contact.email}</a>.
            </p>
          </div>
        </article>
      </div>
    </>
  );
}
