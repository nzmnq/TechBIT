import type { Metadata } from 'next';
import Link from 'next/link';
import { ArrowRightIcon } from '@/components/Icons';
import { BRAND, CONTACTS } from '@/lib/site-config';

export const metadata: Metadata = {
  title: '404 — Сторінку не знайдено | WheelGuard (TechBIT)',
  robots: { index: false, follow: false },
};

const NOT_FOUND_STYLES = `
  *, *::before, *::after { box-sizing: border-box; }
  body {
    margin: 0;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 32px 16px;
    background: #f7f8fa;
    color: #11161c;
    font-family: "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    line-height: 1.6;
  }
  .wg-404-card {
    width: 100%;
    max-width: 520px;
    background: #ffffff;
    border-radius: 20px;
    padding: 36px 28px;
    text-align: center;
    box-shadow: 0 0 0 1px rgba(17, 22, 28, 0.08), 0 8px 24px -8px rgba(17, 22, 28, 0.08);
  }
  .wg-404-brand {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    font-size: 16px;
    font-weight: 600;
    color: #11161c;
  }
  .wg-404-eyebrow {
    margin: 22px 0 0;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #b84309;
  }
  .wg-404-title {
    margin: 8px 0 0;
    font-size: 28px;
    line-height: 1.25;
    font-weight: 600;
    color: #11161c;
  }
  .wg-404-text {
    margin: 12px 0 0;
    font-size: 15px;
    color: #3f4b5b;
  }
  .wg-404-text a {
    color: #11161c;
    font-weight: 600;
  }
  .wg-404-actions {
    margin-top: 24px;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 12px;
  }
  .wg-404-btn-primary, .wg-404-btn-secondary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 48px;
    padding: 0 20px;
    border-radius: 12px;
    font-size: 14px;
    font-weight: 600;
    text-decoration: none;
    gap: 8px;
  }
  .wg-404-btn-primary {
    background: #c2410c;
    color: #ffffff;
  }
  .wg-404-btn-secondary {
    background: #ffffff;
    color: #11161c;
    box-shadow: inset 0 0 0 1px rgba(17, 22, 28, 0.14);
  }
`;

export default function NotFound() {
  return (
    <html lang="uk">
      <body>
        <style>{NOT_FOUND_STYLES}</style>
        <main className="wg-404-card">
          <div className="wg-404-brand">
            <svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true">
              <rect width="32" height="32" rx="8" fill="#11161C" />
              <circle cx="16" cy="16" r="10" stroke="#F1F5F9" strokeWidth="2.2" />
              <circle cx="16" cy="16" r="5.2" stroke="#EA580C" strokeWidth="2" />
              <circle cx="16" cy="16" r="2.2" fill="#EA580C" />
            </svg>
            <span>
              {BRAND.productName} • {BRAND.companyName}
            </span>
          </div>
          <h1 className="wg-404-title">Сторінку не знайдено</h1>
          <p className="wg-404-text">
            Ймовірно, адреса застаріла або містить помилку. Поверніться на головну сторінку WheelGuard або зателефонуйте нам напряму:{' '}
            <a href={CONTACTS.phoneHref}>{CONTACTS.phoneDisplay}</a>.
          </p>
          <p className="wg-404-text" lang="en">
            Page not found. The address may be out of date or mistyped. Go to the English home page or call us.
          </p>

          <div className="wg-404-actions">
            <Link href="/" className="wg-404-btn-primary">
              <span>На головну (UA)</span>
              <ArrowRightIcon size={16} />
            </Link>
            <Link href="/en/" className="wg-404-btn-secondary">
              English Home (EN)
            </Link>
          </div>
        </main>
      </body>
    </html>
  );
}
