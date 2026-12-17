import Link from 'next/link';
import { BrandMarkIcon } from './Icons';
import { SITE_CONFIG, type Locale } from '@/lib/site-config';

interface SiteFooterProps {
  locale: Locale;
}

export function SiteFooter({ locale }: SiteFooterProps) {
  const isUk = locale === 'uk';

  return (
    <footer className="mt-20 border-t border-[#26303d] bg-[#11161d] text-[#d6dce4]">
      <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
        <div className="grid gap-10 md:grid-cols-12">
          <div className="md:col-span-5">
            <Link
              href={isUk ? '/' : '/en/'}
              className="inline-flex items-center gap-3 text-white"
            >
              <BrandMarkIcon className="h-9 w-9 shrink-0 rounded-lg border border-[#2d3a4b]" />
              <span className="flex flex-col leading-tight">
                <span className="text-[17px] font-semibold text-white">
                  {SITE_CONFIG.productName[locale]}
                </span>
                <span className="text-xs text-[#9aa6b5]">
                  {isUk ? `від ${SITE_CONFIG.teamName}` : `by ${SITE_CONFIG.teamName}`}
                </span>
              </span>
            </Link>

            <p className="mt-4 max-w-md text-sm leading-relaxed text-[#b7c2d0]">
              {SITE_CONFIG.canonicalDescription[locale]}
            </p>
            <p className="mt-3 text-sm text-[#9aa6b5]">{SITE_CONFIG.city[locale]}</p>
          </div>

          <div className="md:col-span-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9aa6b5]">
              {isUk ? 'Розділи' : 'Navigation'}
            </h2>
            <ul className="mt-4 space-y-2.5 text-sm">
              {isUk ? (
                <>
                  <li><Link href="/" className="hover:text-white">Головна</Link></li>
                  <li><Link href="/yak-pratsiuie/" className="hover:text-white">Як працює</Link></li>
                  <li><Link href="/porivniannia/" className="hover:text-white">Порівняння</Link></li>
                  <li><Link href="/pytannia/" className="hover:text-white">Питання й відповіді</Link></li>
                  <li><Link href="/statti/" className="hover:text-white">Статті</Link></li>
                  <li><Link href="/pro-nas/" className="hover:text-white">Команда</Link></li>
                  <li><Link href="/kontakty/" className="hover:text-white">Контакти</Link></li>
                </>
              ) : (
                <>
                  <li><Link href="/en/" className="hover:text-white">Home</Link></li>
                  <li><Link href="/en/how-it-works/" className="hover:text-white">How it works</Link></li>
                  <li><Link href="/en/market/" className="hover:text-white">Problem &amp; market</Link></li>
                  <li><Link href="/en/team/" className="hover:text-white">Team</Link></li>
                  <li><Link href="/en/contact/" className="hover:text-white">Contact</Link></li>
                </>
              )}
            </ul>
          </div>

          <div className="md:col-span-4">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9aa6b5]">
              {isUk ? 'Прямий зв’язок' : 'Direct contact'}
            </h2>
            <p className="mt-4 text-sm font-semibold text-white">
              {SITE_CONFIG.contact.personName[locale]}
            </p>
            <p className="mt-0.5 text-xs text-[#9aa6b5]">
              {SITE_CONFIG.contact.personRole[locale]}
            </p>
            <ul className="mt-4 space-y-2 text-sm">
              <li>
                <a href={SITE_CONFIG.contact.phoneHref} className="font-semibold text-[#fb923c] hover:text-[#fdba74]">
                  {SITE_CONFIG.contact.phoneDisplay}
                </a>
              </li>
              <li className="flex flex-wrap gap-4">
                <a href={SITE_CONFIG.contact.viberHref} className="underline decoration-[#475569] underline-offset-4 hover:text-white">
                  Viber
                </a>
                <a
                  href={SITE_CONFIG.contact.telegramHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline decoration-[#475569] underline-offset-4 hover:text-white"
                >
                  Telegram
                </a>
                <a
                  href={`mailto:${SITE_CONFIG.contact.email}`}
                  className="underline decoration-[#475569] underline-offset-4 hover:text-white"
                >
                  {SITE_CONFIG.contact.email}
                </a>
              </li>
            </ul>
            <p className="mt-4 text-xs text-[#9aa6b5]">
              {isUk
                ? 'Ціна за запитом — залежить від кількості модулів (1 модуль = 4 колеса).'
                : 'Price on request — depends on the number of 4-wheel modules.'}
            </p>
          </div>
        </div>

        <div className="mt-12 flex flex-col gap-3 border-t border-[#24303f] pt-6 text-xs text-[#9aa6b5] sm:flex-row sm:items-center sm:justify-between">
          <p>
            &copy; {new Date().getFullYear()} {SITE_CONFIG.teamName}. {SITE_CONFIG.tagline[locale]}.
          </p>
          <div className="flex flex-wrap items-center gap-5">
            <Link href="/polityka-konfidentsiinosti/" className="hover:text-white">
              {isUk ? 'Політика конфіденційності' : 'Privacy Policy (UK)'}
            </Link>
            <Link
              href={isUk ? '/en/' : '/'}
              hrefLang={isUk ? 'en' : 'uk'}
              className="hover:text-white"
            >
              {isUk ? 'English version' : 'Українська версія'}
            </Link>
          </div>
        </div>
      </div>
    </footer>
  );
}
