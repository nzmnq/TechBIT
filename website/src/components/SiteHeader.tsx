import Link from 'next/link';
import { BrandMarkIcon, PhoneIcon } from './Icons';
import { MobileNav, type NavItem } from './MobileNav';
import { SITE_CONFIG, type Locale } from '@/lib/site-config';

const UK_NAV: NavItem[] = [
  { label: 'Як працює', href: '/yak-pratsiuie/' },
  { label: 'Порівняння', href: '/porivniannia/' },
  { label: 'Питання', href: '/pytannia/' },
  { label: 'Статті', href: '/statti/' },
  { label: 'Команда', href: '/pro-nas/' },
  { label: 'Контакти', href: '/kontakty/' },
];

const EN_NAV: NavItem[] = [
  { label: 'How it works', href: '/en/how-it-works/' },
  { label: 'Market', href: '/en/market/' },
  { label: 'Team', href: '/en/team/' },
  { label: 'Contact', href: '/en/contact/' },
];

interface SiteHeaderProps {
  locale: Locale;
}

export function SiteHeader({ locale }: SiteHeaderProps) {
  const navItems = locale === 'uk' ? UK_NAV : EN_NAV;
  const homeHref = locale === 'uk' ? '/' : '/en/';
  const switchLocaleHref = locale === 'uk' ? '/en/' : '/';
  const switchLocaleShort = locale === 'uk' ? 'EN' : 'UA';
  const switchLocaleLong = locale === 'uk' ? 'English version' : 'Українська версія';

  return (
    <header className="sticky top-0 z-40 border-b border-[#e2dfd7] bg-[#f8f7f4]/95 backdrop-blur-sm">
      <div className="relative mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <Link
          href={homeHref}
          className="inline-flex items-center gap-3 rounded-lg pr-2 text-[#141920]"
        >
          <BrandMarkIcon className="h-9 w-9 shrink-0" />
          <span className="flex flex-col leading-tight">
            <span className="text-[17px] font-semibold tracking-tight text-[#141920]">
              {SITE_CONFIG.productName[locale]}
            </span>
            <span className="text-[12px] text-[#5d6878]">
              {locale === 'uk' ? `від ${SITE_CONFIG.teamName}` : `by ${SITE_CONFIG.teamName}`}
            </span>
          </span>
        </Link>

        <nav
          aria-label={locale === 'uk' ? 'Основна навігація' : 'Primary navigation'}
          className="hidden lg:block"
        >
          <ul className="flex items-center gap-1">
            {navItems.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className="inline-flex min-h-[40px] items-center rounded-md px-3 py-2 text-[15px] font-semibold text-[#2d3642] transition-colors duration-150 hover:bg-[#ece9e1] hover:text-[#141920]"
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div className="hidden items-center gap-2.5 lg:flex">
          <Link
            href={switchLocaleHref}
            hrefLang={locale === 'uk' ? 'en' : 'uk'}
            title={switchLocaleLong}
            className="inline-flex min-h-[40px] items-center rounded-lg border border-[#d6d2c8] bg-white px-3 py-1.5 text-sm font-semibold text-[#2d3642] transition-colors duration-150 hover:border-[#9e988c] hover:text-[#141920]"
          >
            {switchLocaleShort}
          </Link>

          <a
            href={SITE_CONFIG.contact.phoneHref}
            className="btn-press inline-flex min-h-[40px] items-center gap-2 rounded-lg bg-[#c2410c] pl-3.5 pr-4 py-2 text-sm font-semibold text-white hover:bg-[#9a3412]"
          >
            <PhoneIcon className="h-4 w-4 shrink-0" />
            <span>{locale === 'uk' ? 'Подзвонити' : 'Call'}</span>
          </a>
        </div>

        <MobileNav
          locale={locale}
          items={navItems}
          switchLocaleHref={switchLocaleHref}
          switchLocaleLabel={switchLocaleLong}
        />
      </div>
    </header>
  );
}
