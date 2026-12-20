interface StatLedgerItem {
  value: string;
  label: string;
  source: string;
  /** Marks the heat-related figure; its row takes the accent wash. */
  heat?: boolean;
}

interface StatLedgerProps {
  items: readonly StatLedgerItem[];
  title: React.ReactNode;
  caption?: string;
  columns: { label: string; value: string; source: string };
}

/* Cost benchmarks as a datasheet table: parameter, value, source. */
export function StatLedger({ items, title, caption, columns }: StatLedgerProps) {
  return (
    <div>
      <p className="ds-table-title">{title}</p>
      <div className="mt-2 overflow-x-auto">
        <table className="ds-table min-w-[34rem] lg:min-w-0">
          <thead>
            <tr>
              <th scope="col" className="w-[34%]">{columns.label}</th>
              <th scope="col" className="w-[22%]">{columns.value}</th>
              <th scope="col">{columns.source}</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.label} className={item.heat ? 'ds-row-hot' : undefined}>
                <td className="ds-strong">{item.label}</td>
                <td
                  className={`font-mono text-base font-bold tabular-nums ${
                    item.heat ? 'text-accent-text' : 'text-ink'
                  }`}
                >
                  {item.value}
                </td>
                <td className="text-sm">{item.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {caption && <p className="ds-caption mt-2">{caption}</p>}
    </div>
  );
}
