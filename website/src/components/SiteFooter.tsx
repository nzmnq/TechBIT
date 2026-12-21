import Link from 'next/link';
import { BRAND, CONTACTS, NAV_EN, NAV_UK, type Locale } from '@/lib/site-config';
import { Wordmark } from './Wordmark';

/* Clean datasheet footer: zero placeholder text, full TechBIT team attribution, accessible logo link. */
export function SiteFooter({ locale }: { locale: Locale }) {
  const isUk = locale === 'uk';
  const navItems = isUk ? NAV_UK : NAV_EN;
  const label = 'text-xs font-bold uppercase tracking-[0.12em] text-ink';

  return (
    <footer className="mt-16 border-t-2 border-ink bg-white">
      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid gap-8 md:grid-cols-12">
          <div className="md:col-span-5">
            <Link
              href={isUk ? '/' : '/en/'}
              aria-label={isUk ? 'WheelGuard by TechBIT — на головну' : 'WheelGuard by TechBIT — Home'}
              className="inline-flex items-center text-ink"
            >
              <Wordmark className="text-[26px]" hotClassName="text-accent" />
            </Link>
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-ink-secondary">
              {isUk
                ? 'Система безперервного контролю гальм, коліс і підшипників комерційних вантажівок та напівпричепів. Розробка TechBIT, Львів.'
                : 'Continuous brake, wheel, and hub-bearing monitoring for commercial trucks and semi-trailers. Developed by TechBIT in Lviv, Ukraine.'}
            </p>
            <p className="mt-2.5 text-xs text-ink-muted">
              {isUk
                ? 'Ціна за запитом залежно від складу автопарку. Сайт не використовує cookies.'
                : 'Pricing on request by fleet size. This static site uses no cookies.'}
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
                <a
                  href={CONTACTS.phoneHref}
                  title={
                    isUk
                      ? `Подзвонити: ${CONTACTS.contactPersonUk} (${CONTACTS.phoneDisplay})`
                      : `Call ${CONTACTS.contactPersonEn} (${CONTACTS.phoneDisplay})`
                  }
                  className="font-mono font-semibold text-ink hover:text-accent-text"
                >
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
            </ul>
          </div>
        </div>

        <div className="mt-8 flex flex-col gap-2 border-t border-ink pt-5 text-xs text-ink-muted sm:flex-row sm:items-center sm:justify-between">
          <p>
            © {new Date().getFullYear()} {BRAND.companyName} — {BRAND.productName}.{' '}
            {isUk ? 'Усі права захищено.' : 'All rights reserved.'}
          </p>
          <p className="font-mono">
            {BRAND.productName} · wheelguard.pp.ua
          </p>
        </div>
      </div>
    </footer>
  );
}
