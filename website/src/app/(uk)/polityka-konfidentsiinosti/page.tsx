import { CONTACTS } from '@/lib/site-config';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/polityka-konfidentsiinosti/',
  title: 'Політика конфіденційності',
  description:
    'Офіційний сайт WheelGuard (TechBIT) не використовує cookies, рекламні трекери та веб-форми збору персональних даних.',
});

export default function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Головна', path: '/' },
          { name: 'Політика конфіденційності', path: '/polityka-konfidentsiinosti/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Політика конфіденційності' }]} />

      <h1 className="text-3xl font-semibold tracking-tight text-[#11161C]">
        Політика конфіденційності
      </h1>
      <p className="mt-2 text-xs text-[#5A6779]">Останнє оновлення: 20 грудня 2026 року</p>

      <div className="prose-wg mt-6">
        <p>
          Офіційний інформаційний сайт системи <strong>WheelGuard</strong> від команди <strong>TechBIT</strong> (Львів, Україна) створений як повністю статичний веб-ресурс із мінімальним втручанням у приватність відвідувачів.
        </p>

        <h2>1. Cookies та локальне сховище</h2>
        <p>
          Цей сайт <strong>не встановлює жодних файлів cookie</strong>, не використовує рекламні пікселі, ремаркетинг або сторонні скрипти відстеження поведінки.
        </p>

        <h2>2. Персональні дані на сайті</h2>
        <p>
          На сайті відсутні веб-форми, особисті кабінети та бази даних користувачів. Якщо ви самостійно телефонуєте нам або пишете в Telegram, Viber чи на електронну пошту{' '}
          <a href={CONTACTS.emailHref}>{CONTACTS.email}</a>, ми використовуємо надану вами інформацію виключно для відповіді на ваш запит і підготовки технічної специфікації.
        </p>

        <h2>3. Журнали веб-сервера хостингу</h2>
        <p>
          Як і будь-який веб-ресурс, інфраструктура хостингу може тимчасово обробляти технічні параметри HTTP-запиту (IP-адреса, тип браузера, адреса сторінки) виключно для забезпечення доступності сайту й захисту від мережевих атак.
        </p>

        <h2>4. Контакт з питань конфіденційності</h2>
        <p>
          З будь-яких питань щодо обробки звернень звертайтеся на електронну пошту{' '}
          <a href={CONTACTS.emailHref}>{CONTACTS.email}</a> або за телефоном{' '}
          <a href={CONTACTS.phoneHref}>{CONTACTS.phoneDisplay}</a> ({CONTACTS.contactPersonUk}, {CONTACTS.locationUk}).
        </p>
      </div>
    </div>
  );
}
