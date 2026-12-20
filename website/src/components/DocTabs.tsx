'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { Locale, NavItem } from '@/lib/site-config';

/* Section tab bar under the masthead, like the link strip on a datasheet's first page. */
export function DocTabs({ locale, items }: { locale: Locale; items: readonly NavItem[] }) {
  const pathname = usePathname() || '/';

  return (
    <nav
      aria-label={locale === 'uk' ? 'Основна навігація' : 'Primary navigation'}
      className="hidden border-b border-ink bg-surface-subtle lg:block"
    >
      <ul className="mx-auto flex max-w-6xl px-4 sm:px-6 lg:px-8">
        {items.map((item) => {
          const active = pathname === item.href || pathname.startsWith(item.href);
          return (
            <li key={item.href} className="border-r border-hair first:border-l">
              <Link
                href={item.href}
                aria-current={active ? 'page' : undefined}
                className={`flex h-12 items-center px-5 text-[15px] font-semibold transition-colors duration-150 ${
                  active
                    ? 'bg-white text-ink shadow-[inset_0_-3px_0_var(--color-accent)]'
                    : 'text-ink-secondary hover:bg-white hover:text-ink'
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
