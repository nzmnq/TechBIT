'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { Locale, NavItem } from '@/lib/site-config';

/* Section links inside the sticky header band. Below `xl` MobileNav takes over. */
export function HeaderNav({ locale, items }: { locale: Locale; items: readonly NavItem[] }) {
  const pathname = usePathname() || '/';

  return (
    <nav
      aria-label={locale === 'uk' ? 'Основна навігація' : 'Primary navigation'}
      className="hidden self-stretch xl:block"
    >
      <ul className="flex h-full">
        {items.map((item) => {
          const active = pathname.startsWith(item.href);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? 'page' : undefined}
                className={`flex h-full items-center whitespace-nowrap px-3 text-[15px] font-semibold text-white transition-colors duration-150 hover:bg-accent-hover focus-visible:outline-white focus-visible:-outline-offset-4 ${
                  active ? 'shadow-[inset_0_-4px_0_#ffffff]' : ''
                }`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
