import Link from 'next/link';
import { CONTACTS, TEAM_MEMBERS } from '@/lib/site-config';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/kontakty/',
  title: 'Контакти TechBIT — розрахунок WheelGuard',
  description:
    'Прямі контакти команди TechBIT (Львів) для прорахунку WheelGuard: +380 (96) 923-04-68, Viber, Telegram @Techbitcorp, techbit.corp@gmail.com.',
});

export default function ContactsUkPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Головна', path: '/' },
          { name: 'Контакти', path: '/kontakty/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Контакти' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Контакти TechBIT (WheelGuard)
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-secondary sm:text-lg">
          Ми не ховаємо контакти за формами зворотного зв’язку. Зателефонуйте або напишіть нам напряму — обговоримо склад вашого автопарку й підготуємо комерційну специфікацію.
        </p>
      </header>

      <div className="mt-10 grid gap-6 lg:grid-cols-12">
        <section className="surface-card rounded-none p-6 sm:p-8 lg:col-span-7">
          <h2 className="text-xl font-semibold text-ink">Основний контакт</h2>
          <dl className="mt-5 divide-y divide-ink/8 text-sm">
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Контактна особа</dt>
              <dd className="font-semibold text-ink sm:col-span-2">{CONTACTS.contactPersonUk}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Місто</dt>
              <dd className="text-ink sm:col-span-2">{CONTACTS.locationUk}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Телефон / Viber</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.phoneHref}
                  title={`Подзвонити: ${CONTACTS.contactPersonUk} (${CONTACTS.phoneDisplay})`}
                  className="tabular-nums text-base font-semibold text-accent-text hover:text-accent"
                >
                  {CONTACTS.phoneDisplay}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Telegram</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.telegramHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-semibold text-ink underline hover:text-accent-text"
                >
                  {CONTACTS.telegramHandle}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Електронна пошта</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.emailHref}
                  className="font-semibold text-ink underline hover:text-accent-text"
                >
                  {CONTACTS.email}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Вартість</dt>
              <dd className="text-ink-secondary sm:col-span-2">
                Ціна за запитом — залежить від кількості тягачів, напівпричепів і конфігурації осей.
              </dd>
            </div>
          </dl>

          <div className="mt-6 border-t border-ink/8 pt-6">
            <ContactActions locale="uk" />
          </div>
        </section>

        <aside className="space-y-4 lg:col-span-5">
          <div className="surface-card rounded-none p-6">
            <h2 className="text-lg font-semibold text-ink">
              Що варто підготувати перед розмовою?
            </h2>
            <p className="mt-2 text-sm text-ink-secondary">
              Щоб ми могли швидко порахувати склад рішення під ваш парк, достатньо чотирьох відповідей:
            </p>
            <ol className="mt-4 list-decimal space-y-2 pl-5 text-sm text-ink-secondary">
              <li>Скільки тягачів і скільки напівпричепів плануєте оснастити.</li>
              <li>Які типи осей переважають (наприклад, 2-вісний тягач + 3-вісний напівпричіп із підйомною віссю).</li>
              <li>Чи відбувається регулярне перечеплення причепів між тягачами.</li>
              <li>Чи потрібні сповіщення диспетчеру з геолокацією.</li>
            </ol>
          </div>

          <div className="surface-card rounded-none p-6">
            <h2 className="text-lg font-semibold text-ink">Команда TechBIT</h2>
            <ul className="mt-3 space-y-2.5 text-sm text-ink-secondary">
              {TEAM_MEMBERS.map((m) => (
                <li key={m.id} className="flex flex-col">
                  <span className="font-semibold text-ink">{m.nameUk}</span>
                  <span className="text-xs text-ink-muted">{m.roleUk}</span>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-ink-muted">
              Докладніше про команду — на сторінці{' '}
              <Link href="/pro-nas/" className="font-semibold text-accent-text underline">
                Команда TechBIT
              </Link>
              .
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
