import Link from 'next/link';
import { BRAND, CONTACTS, NAV_EN, NAV_UK, type Locale } from '@/lib/site-config';
import { BrandMark } from './Icons';

export function SiteFooter({ locale }: { locale: Locale }) {
  const isUk = locale === 'uk';
  const navItems = isUk ? NAV_UK : NAV_EN;

  return (
    <footer className="mt-20 border-t border-[#11161C]/10 bg-white">
      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="grid gap-10 md:grid-cols-12">
          {/* Brand summary */}
          <div className="md:col-span-5">
            <Link
              href={isUk ? '/' : '/en/'}
              className="inline-flex items-center gap-2.5 text-[#11161C]"
            >
              <BrandMark className="h-8 w-8" />
              <span className="text-base font-semibold tracking-tight">
                {BRAND.productName}{' '}
                <span className="font-normal text-[#5A6779]">— {BRAND.companyName}</span>
              </span>
            </Link>
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-[#3F4B5B]">
              {isUk
                ? 'Система безперервного контролю температури та вібрації гальм, коліс і підшипників вантажних автомобілів та напівпричепів. Розробка у Львові.'
                : 'Continuous temperature and vibration monitoring for heavy truck and semi-trailer brakes, wheels, and hub bearings. Engineered in Lviv, Ukraine.'}
            </p>
            <p className="mt-3 text-xs text-[#5A6779]">
              {isUk
                ? 'Ціна формується за запитом залежно від кількості тягачів та напівпричепів. Сайт не використовує cookies.'
                : 'Pricing on request based on fleet axle count and tractor/trailer mix. This static site uses zero cookies.'}
            </p>
          </div>

          {/* Navigation */}
          <div className="md:col-span-3">
            <h2 className="text-xs font-semibold uppercase tracking-[0.08em] text-[#5A6779]">
              {isUk ? 'Розділи' : 'Navigation'}
            </h2>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <Link href={isUk ? '/' : '/en/'} className="text-[#3F4B5B] hover:text-[#11161C]">
                  {isUk ? 'Головна' : 'Overview'}
                </Link>
              </li>
              {navItems.map((item) => (
                <li key={item.href}>
                  <Link href={item.href} className="text-[#3F4B5B] hover:text-[#11161C]">
                    {item.label}
                  </Link>
                </li>
              ))}
              {isUk && (
                <li>
                  <Link
                    href="/polityka-konfidentsiinosti/"
                    className="text-[#3F4B5B] hover:text-[#11161C]"
                  >
                    Політика конфіденційності
                  </Link>
                </li>
              )}
              <li>
                <Link
                  href={isUk ? '/en/' : '/'}
                  hrefLang={isUk ? 'en' : 'uk'}
                  className="font-semibold text-[#B84309] hover:text-[#EA580C]"
                >
                  {isUk ? 'English version →' : 'Українська версія →'}
                </Link>
              </li>
            </ul>
          </div>

          {/* Direct Contacts */}
          <div className="md:col-span-4">
            <h2 className="text-xs font-semibold uppercase tracking-[0.08em] text-[#5A6779]">
              {isUk ? 'Прямі контакти' : 'Direct Contact'}
            </h2>
            <ul className="mt-3 space-y-2 text-sm text-[#3F4B5B]">
              <li className="font-semibold text-[#11161C]">
                {isUk ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn} •{' '}
                {isUk ? CONTACTS.locationUk : CONTACTS.locationEn}
              </li>
              <li>
                <a
                  href={CONTACTS.phoneHref}
                  className="tabular-nums font-semibold text-[#11161C] hover:text-[#B84309]"
                >
                  {CONTACTS.phoneDisplay}
                </a>
              </li>
              <li>
                <a
                  href={CONTACTS.telegramHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-[#11161C]"
                >
                  Telegram: {CONTACTS.telegramHandle}
                </a>
              </li>
              <li>
                <a href={CONTACTS.viberHref} className="hover:text-[#11161C]">
                  Viber: <span className="tabular-nums">{CONTACTS.phoneDisplay}</span>
                </a>
              </li>
              <li>
                <a href={CONTACTS.emailHref} className="hover:text-[#11161C]">
                  {CONTACTS.email}
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-10 flex flex-col gap-2 border-t border-[#11161C]/10 pt-6 text-xs text-[#5A6779] sm:flex-row sm:items-center sm:justify-between">
          <p>
            © {new Date().getFullYear()} {BRAND.companyName} — {BRAND.productName}.{' '}
            {isUk ? 'Усі права захищено.' : 'All rights reserved.'}
          </p>
          <p>
            <a href="/llms.txt" className="hover:text-[#11161C]">
              llms.txt
            </a>
            {' · '}
            <a href="/sitemap.xml" className="hover:text-[#11161C]">
              sitemap.xml
            </a>
          </p>
        </div>
      </div>
    </footer>
  );
}
