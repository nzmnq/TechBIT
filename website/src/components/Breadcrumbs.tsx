import Link from 'next/link';
import type { BreadcrumbItem } from '@/lib/seo';
import type { Locale } from '@/lib/site-config';

interface BreadcrumbsProps {
  items: BreadcrumbItem[];
  locale: Locale;
}

export function Breadcrumbs({ items, locale }: BreadcrumbsProps) {
  return (
    <nav
      aria-label={locale === 'uk' ? 'Навігаційний ланцюжок' : 'Breadcrumb'}
      className="mb-6 text-sm text-[#5d6878]"
    >
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1;
          return (
            <li key={item.path} className="inline-flex items-center gap-2">
              {idx > 0 && (
                <span aria-hidden="true" className="text-[#a39e93]">
                  /
                </span>
              )}
              {isLast ? (
                <span aria-current="page" className="font-semibold text-[#141920]">
                  {item.name}
                </span>
              ) : (
                <Link
                  href={item.path}
                  className="underline decoration-[#c8c3b8] underline-offset-4 hover:text-[#c2410c]"
                >
                  {item.name}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
