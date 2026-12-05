import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import '@/app/globals.css';
import { plexSans } from '@/lib/font';
import { SITE_CONFIG, SITE_URL } from '@/lib/site-config';
import { getOrganizationJsonLd, getWebSiteJsonLd } from '@/lib/seo';
import { SiteHeader } from '@/components/SiteHeader';
import { SiteFooter } from '@/components/SiteFooter';
import { JsonLd } from '@/components/JsonLd';
import { AnalyticsBeacon } from '@/components/AnalyticsBeacon';

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: `${SITE_CONFIG.tagline.en}`,
    template: `%s | ${SITE_CONFIG.productName.en} (${SITE_CONFIG.teamName})`,
  },
  description: SITE_CONFIG.canonicalDescription.en,
  icons: {
    icon: '/favicon.svg',
  },
};

export default function EnRootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={plexSans.variable}>
      <body className="flex min-h-screen flex-col">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-[#11161d] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
        >
          Skip to main content
        </a>

        <JsonLd data={getOrganizationJsonLd('en')} />
        <JsonLd data={getWebSiteJsonLd('en')} />

        <SiteHeader locale="en" />

        <main id="main-content" className="flex-1">
          {children}
        </main>

        <SiteFooter locale="en" />
        <AnalyticsBeacon />
      </body>
    </html>
  );
}
