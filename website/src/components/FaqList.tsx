import { ChevronDownIcon } from './Icons';

export interface FaqItem {
  question: string;
  answer: string;
}

export function FaqList({ items }: { items: readonly FaqItem[] }) {
  return (
    <div className="space-y-3">
      {items.map((item, index) => (
        <details
          key={item.question}
          open={index === 0}
          className="surface-card group rounded-2xl px-5 py-4 sm:px-6"
        >
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-4 text-base font-semibold text-[#11161C] [&::-webkit-details-marker]:hidden">
            <span>{item.question}</span>
            <ChevronDownIcon
              size={18}
              className="shrink-0 text-[#5A6779] transition-transform duration-150 ease-out group-open:rotate-180"
            />
          </summary>
          <p className="mt-3 border-t border-[#11161C]/8 pt-3 text-sm leading-relaxed text-[#3F4B5B] sm:text-[15px]">
            {item.answer}
          </p>
        </details>
      ))}
    </div>
  );
}
