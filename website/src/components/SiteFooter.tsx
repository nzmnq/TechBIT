import Link from 'next/link';
import { BRAND, CONTACTS, NAV_EN, NAV_UK, type Locale } from '@/lib/site-config';
import { Wordmark } from './Wordmark';

export const DOC_ID = 'TB-WG-001A';

/* Datasheet back matter: the notice about preview values, the index, the document line. */
export function SiteFooter({ locale }: { locale: Locale }) {
  const isUk = locale === 'uk';
  const navItems = isUk ? NAV_UK : NAV_EN;
  const label = 'text-xs font-bold uppercase tracking-[0.12em] text-ink';

  return (
    <footer className="mt-24">
      <div className="border-y border-ink bg-surface-subtle">
        <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
          <h2 className={label}>{isUk ? 'Важливе повідомлення' : 'Important notice'}</h2>
          <p className="mt-3 max-w-[66ch] text-sm leading-relaxed text-ink-secondary">
            {isUk ? (
              <>
                Цей документ описує продукт на етапі попереднього випуску. Значення, позначені{' '}
                <span className="ds-dagger">‡</span>, — заглушки, які команда замінить підтвердженими даними. Ціна
                формується за запитом залежно від кількості тягачів і напівпричепів. Сайт не використовує cookies.
              </>
            ) : (
              <>
                This document describes a product in preview. Values marked <span className="ds-dagger">‡</span> are
                placeholders the team will replace with confirmed data. Pricing on request by fleet size. This site uses
                no cookies.
              </>
            )}
          </p>
        </div>
      </div>

      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="grid gap-10 md:grid-cols-12">
          <div className="md:col-span-5">
            <Link href={isUk ? '/' : '/en/'} className="inline-flex items-center text-ink">
              <Wordmark className="text-[26px]" hotClassName="text-accent" />
            </Link>
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-ink-secondary">
              {isUk
                ? 'Система безперервного контролю температури та вібрації гальм, коліс і підшипників вантажних автомобілів та напівпричепів. Розробка TechBIT, Львів.'
                : 'Continuous temperature and vibration monitoring for heavy truck and semi-trailer brakes, wheels, and hub bearings. Engineered by TechBIT in Lviv, Ukraine.'}
            </p>
          </div>

          <div className="md:col-span-3">
            <h2 className={label}>{isUk ? 'Розділи' : 'Sections'}</h2>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <Link href={isUk ? '/' : '/en/'} className="text-ink-secondary hover:text-ink">
                  {isUk ? 'Головна' : 'Overview'}
                </Link>
              </li>
              {navItems.map((item) => (
                <li key={item.href}>
                  <Link href={item.href} className="text-ink-secondary hover:text-ink">
                    {item.label}
                  </Link>
                </li>
              ))}
              {isUk && (
                <li>
                  <Link href="/polityka-konfidentsiinosti/" className="text-ink-secondary hover:text-ink">
                    Політика конфіденційності
                  </Link>
                </li>
              )}
              <li>
                <Link href={isUk ? '/en/' : '/'} hrefLang={isUk ? 'en' : 'uk'} className="text-link font-semibold">
                  {isUk ? 'English version' : 'Українська версія'}
                </Link>
              </li>
            </ul>
          </div>

          <div className="md:col-span-4">
            <h2 className={label}>{isUk ? 'Прямі контакти' : 'Direct contact'}</h2>
            <ul className="mt-3 space-y-2 text-sm text-ink-secondary">
              <li className="font-semibold text-ink">
                {isUk ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn} ·{' '}
                {isUk ? CONTACTS.locationUk : CONTACTS.locationEn}
              </li>
              <li>
                <a href={CONTACTS.phoneHref} className="font-mono font-semibold text-ink hover:text-accent-text">
                  {CONTACTS.phoneDisplay}
                </a>
              </li>
              <li>
                <a href={CONTACTS.telegramHref} target="_blank" rel="noopener noreferrer" className="hover:text-ink">
                  Telegram: {CONTACTS.telegramHandle}
                </a>
              </li>
              <li>
                <a href={CONTACTS.viberHref} className="hover:text-ink">
                  Viber: <span className="font-mono">{CONTACTS.phoneDisplay}</span>
                </a>
              </li>
              <li>
                <a href={CONTACTS.emailHref} className="hover:text-ink">
                  {CONTACTS.email}
                </a>
              </li>
              <li className="ds-tbd">
                {isUk ? 'Доменна пошта' : 'Domain email'}: lorem@ipsum.ua <span className="ds-dagger">‡</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-10 flex flex-col gap-2 border-t border-ink pt-5 text-xs text-ink-muted sm:flex-row sm:items-center sm:justify-between">
          <p>
            © {new Date().getFullYear()} {BRAND.companyName} — {BRAND.productName}.{' '}
            {isUk ? 'Усі права захищено.' : 'All rights reserved.'}
          </p>
          <p className="font-mono">
            {BRAND.productName} · {DOC_ID} · {isUk ? 'грудень 2026' : 'December 2026'}
          </p>
        </div>
      </div>
    </footer>
  );
}
