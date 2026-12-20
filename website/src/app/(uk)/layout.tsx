import type { Metadata, Viewport } from 'next';
import { JetBrains_Mono, Roboto_Flex } from 'next/font/google';
import { BRAND, SITE_URL } from '@/lib/site-config';
import { buildOrganizationJsonLd, buildWebSiteJsonLd } from '@/lib/seo';
import { SiteHeader } from '@/components/SiteHeader';
import { SiteFooter } from '@/components/SiteFooter';
import { JsonLd } from '@/components/JsonLd';
import { SpeculationRules } from '@/components/SpeculationRules';
import '../globals.css';

const robotoFlex = Roboto_Flex({
  subsets: ['latin', 'cyrillic'],
  axes: ['wdth'],
  display: 'swap',
  variable: '--font-roboto-flex',
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin', 'cyrillic'],
  weight: ['400', '500', '700'],
  display: 'swap',
  variable: '--font-jetbrains-mono',
});

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: '#C2410C',
};

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: `${BRAND.productName} (${BRAND.companyName}) — контроль гальм, коліс і підшипників вантажівок`,
    template: `%s | ${BRAND.productName} (${BRAND.companyName})`,
  },
  description: BRAND.taglineUk,
  icons: {
    icon: [
      { url: '/favicon.svg', type: 'image/svg+xml' },
      { url: '/icon-32.png', sizes: '32x32', type: 'image/png' },
    ],
    apple: [{ url: '/apple-touch-icon.png', sizes: '180x180' }],
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default function UkLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="uk" className={`${robotoFlex.variable} ${jetbrainsMono.variable}`}>
      <body className="flex min-h-screen flex-col bg-canvas text-ink antialiased">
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
