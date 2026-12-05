import Script from 'next/script';
import { SITE_CONFIG } from '@/lib/site-config';

/**
 * Лічильник відвідувань без cookie і без банера згоди (розділ 12 плану).
 * Підключається лише коли задано NEXT_PUBLIC_CF_BEACON_TOKEN.
 */
export function AnalyticsBeacon() {
  const token = SITE_CONFIG.analytics.cloudflareBeaconToken;
  if (!token) return null;

  return (
    <Script
      src="https://static.cloudflareinsights.com/beacon.min.js"
      data-cf-beacon={JSON.stringify({ token })}
      strategy="afterInteractive"
    />
  );
}
