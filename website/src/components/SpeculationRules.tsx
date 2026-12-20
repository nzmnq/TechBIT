/**
 * Core Web Vitals optimization (Speculation Rules API):
 * Conservatively prerenders/prefetches same-origin internal pages on pointer hover
 * so page transitions feel instantaneous while keeping bandwidth negligible.
 */
export function SpeculationRules() {
  const rules = {
    prefetch: [
      {
        where: {
          and: [
            { href_matches: '/*' },
            { not: { href_matches: '/media/*' } },
          ],
        },
        eagerness: 'moderate',
      },
    ],
  };

  return (
    <script
      type="speculationrules"
      dangerouslySetInnerHTML={{ __html: JSON.stringify(rules) }}
    />
  );
}
