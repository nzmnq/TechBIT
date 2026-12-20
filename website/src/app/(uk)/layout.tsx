import type { Metadata, Viewport } from 'next';
import { IBM_Plex_Sans } from 'next/font/google';
import { BRAND, SITE_URL } from '@/lib/site-config';
import { buildOrganizationJsonLd, buildWebSiteJsonLd } from '@/lib/seo';
import { SiteHeader } from '@/components/SiteHeader';
import { SiteFooter } from '@/components/SiteFooter';
import { JsonLd } from '@/components/JsonLd';
import { SpeculationRules } from '@/components/SpeculationRules';
import '../globals.css';

const ibmPlexSans = IBM_Plex_Sans({
  subsets: ['latin', 'cyrillic'],
  weight: ['400', '600'],
  display: 'swap',
  variable: '--font-ibm-plex-sans',
});

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: '#11161C',
};

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: `${BRAND.productName} (${BRAND.companyName}) — контроль гальм, коліс і підшипників вантажівок`,
    template: `%s | ${BRAND.productName} (${BRAND.companyName})`,
  },
  description: BRAND.taglineUk,
  icons: {
    icon: [{ url: '/favicon.svg', type: 'image/svg+xml' }],
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default function UkLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="uk" className={ibmPlexSans.variable}>
      <body className="flex min-h-screen flex-col bg-[#F7F8FA] text-[#11161C] antialiased">
        <a href="#main-content" className="skip-link">
          Перейти до основного вмісту
        </a>
        <JsonLd data={[buildOrganizationJsonLd('uk'), buildWebSiteJsonLd('uk')]} />
        <SpeculationRules />
        <SiteHeader locale="uk" />
        <main id="main-content" className="flex-1">
          {children}
        </main>
        <SiteFooter locale="uk" />
      </body>
    </html>
  );
}
