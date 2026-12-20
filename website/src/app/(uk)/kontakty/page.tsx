import Link from 'next/link';
import { CONTACTS, TEAM_MEMBERS } from '@/lib/site-config';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/kontakty/',
  title: 'Контакти TechBIT — замовити розрахунок WheelGuard',
  description:
    'Прямі контакти розробників WheelGuard (TechBIT, Львів): телефон +380 (96) 923-04-68, Viber, Telegram @Techbitcorp та email techbit.corp@gmail.com. Ціна за запитом.',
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
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Прямий зв’язок • без форм і посередників
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Контакти TechBIT (WheelGuard)
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          Ми не ховаємо контакти за формами зворотного зв’язку. Зателефонуйте або напишіть напряму — обговоримо технічні деталі, кількість тягачів та напівпричепів і підготуємо комерційну специфікацію.
        </p>
      </header>

      <div className="mt-10 grid gap-6 lg:grid-cols-12">
        <section className="surface-card rounded-[20px] p-6 sm:p-8 lg:col-span-7">
          <h2 className="text-xl font-semibold text-[#11161C]">Основний контакт</h2>
          <dl className="mt-5 divide-y divide-[#11161C]/8 text-sm">
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Контактна особа</dt>
              <dd className="font-semibold text-[#11161C] sm:col-span-2">{CONTACTS.contactPersonUk}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Місто</dt>
              <dd className="text-[#11161C] sm:col-span-2">{CONTACTS.locationUk}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Телефон / Viber</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.phoneHref}
                  className="tabular-nums text-base font-semibold text-[#B84309] hover:text-[#EA580C]"
                >
                  {CONTACTS.phoneDisplay}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Telegram</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.telegramHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-semibold text-[#11161C] underline hover:text-[#B84309]"
                >
                  {CONTACTS.telegramHandle}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Електронна пошта</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.emailHref}
                  className="font-semibold text-[#11161C] underline hover:text-[#B84309]"
                >
                  {CONTACTS.email}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-[#5A6779]">Вартість</dt>
              <dd className="text-[#3F4B5B] sm:col-span-2">
                Ціна за запитом — залежить від кількості тягачів, напівпричепів і конфігурації осей.
              </dd>
            </div>
          </dl>

          <div className="mt-6 border-t border-[#11161C]/8 pt-6">
            <ContactActions locale="uk" />
          </div>
        </section>

        <aside className="space-y-4 lg:col-span-5">
          <div className="surface-card rounded-[20px] p-6">
            <h2 className="text-lg font-semibold text-[#11161C]">
              Що варто підготувати перед розмовою?
            </h2>
            <p className="mt-2 text-sm text-[#3F4B5B]">
              Щоб ми могли швидко порахувати склад комплекту під ваш парк, достатньо чотирьох відповідей:
            </p>
            <ol className="mt-4 list-decimal space-y-2 pl-5 text-sm text-[#3F4B5B]">
              <li>Скільки тягачів і скільки напівпричепів плануєте оснастити.</li>
              <li>Які типи осей переважають (наприклад, 2-вісний тягач + 3-вісний напівпричіп із підйомною віссю).</li>
              <li>Чи відбувається регулярне перечеплення причепів між тягачами.</li>
              <li>Чи потрібні сповіщення диспетчеру з геолокацією (через 1 SIM у кабіні).</li>
            </ol>
          </div>

          <div className="surface-card rounded-[20px] p-6">
            <h2 className="text-lg font-semibold text-[#11161C]">Інженерна команда</h2>
            <ul className="mt-3 space-y-2.5 text-sm text-[#3F4B5B]">
              {TEAM_MEMBERS.map((m) => (
                <li key={m.id} className="flex flex-col">
                  <span className="font-semibold text-[#11161C]">{m.nameUk}</span>
                  <a href={`mailto:${m.email}`} className="text-xs text-[#5A6779] hover:text-[#B84309]">
                    {m.email}
                  </a>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-[#5A6779]">
              Докладніше про ролі — на сторінці{' '}
              <Link href="/pro-nas/" className="font-semibold text-[#B84309] underline">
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
