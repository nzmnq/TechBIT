import Link from 'next/link';
import { ChevronDownIcon } from './Icons';

export interface FaqItem {
  question: string;
  answer: string;
  /** Article that goes deeper, linked under the answer. */
  article?: { href: string; label: string };
}

/* Questions as a ruled list: an ink rule on top, hairlines between entries. */
export function FaqList({ items }: { items: readonly FaqItem[] }) {
  return (
    <div className="border-t-2 border-ink">
      {items.map((item, index) => (
        <details key={item.question} open={index === 0} className="faq-item group border-b border-hair">
          <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-3 text-base font-bold text-ink hover:text-accent-text [&::-webkit-details-marker]:hidden">
            <span>{item.question}</span>
            <ChevronDownIcon
              size={18}
              className="shrink-0 text-ink transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] group-open:rotate-180 motion-reduce:transition-none"
            />
          </summary>
          <div className="max-w-[68ch] pb-4 text-sm leading-relaxed text-ink-secondary sm:text-[15px]">
            <p>{item.answer}</p>
            {item.article ? (
              <p className="mt-2">
                <Link href={item.article.href} className="font-semibold text-accent-text underline">
                  {item.article.label}
                </Link>
              </p>
            ) : null}
          </div>
        </details>
      ))}
    </div>
  );
}
