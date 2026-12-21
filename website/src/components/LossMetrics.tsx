import { PriceReel } from './PriceReel';

export interface LossMetric {
  value: string;
  label: string;
  source: string;
  /** Heat-related figure: takes the accent wash. */
  heat: boolean;
}

/** What one overheated wheel costs: rows with large figures on phones, a strip on desktop. */
export function LossMetrics({ items }: { items: readonly LossMetric[] }) {
  return (
    <dl className="mt-4 grid divide-y divide-hair border border-hair bg-white sm:grid-cols-2 sm:gap-px sm:divide-y-0 sm:bg-hair lg:grid-cols-4">
      {items.map((item) => (
        <div
          key={item.label}
          className={`flex flex-col-reverse justify-end px-4 py-4 sm:flex-col sm:justify-start ${item.heat ? 'bg-accent-tint' : 'bg-white'}`}
        >
          <dt className="mt-1 text-sm leading-snug text-ink-secondary sm:mt-0 sm:text-xs">
            {item.label}
            <span className="mt-1 block text-xs text-ink-muted sm:hidden">{item.source}</span>
          </dt>
          <dd
            className={`font-mono text-[1.875rem] font-bold leading-tight tabular-nums tracking-tight sm:mt-1.5 sm:text-2xl sm:tracking-normal ${
              item.heat ? 'text-accent-text' : 'text-ink'
            }`}
          >
            <PriceReel value={item.value} />
          </dd>
          <dd className="mt-1 hidden text-[11px] text-ink-muted sm:block">{item.source}</dd>
        </div>
      ))}
    </dl>
  );
}
