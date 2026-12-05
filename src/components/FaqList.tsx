export interface FaqItem {
  question: string;
  answer: string;
}

interface FaqListProps {
  items: ReadonlyArray<FaqItem>;
  headingLevel?: 'h2' | 'h3';
}

/**
 * Усі відповіді одразу присутні у видимій розмітці HTML:
 * легко читати з телефону та цитувати пошуковими системами й ШІ.
 */
export function FaqList({ items, headingLevel = 'h2' }: FaqListProps) {
  const Heading = headingLevel;

  return (
    <div className="space-y-4">
      {items.map((item) => (
        <article
          key={item.question}
          className="surface-card rounded-2xl p-5 sm:p-6"
        >
          <Heading className="text-lg font-semibold leading-snug text-[#141920]">
            {item.question}
          </Heading>
          <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
            {item.answer}
          </p>
        </article>
      ))}
    </div>
  );
}
