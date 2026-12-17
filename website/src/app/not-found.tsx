import type { Metadata } from 'next';
import Link from 'next/link';
import '@/app/globals.css';
import { plexSans } from '@/lib/font';
import { SITE_CONFIG } from '@/lib/site-config';
import { SiteHeader } from '@/components/SiteHeader';
import { SiteFooter } from '@/components/SiteFooter';

export const metadata: Metadata = {
  title: `Сторінку не знайдено | ${SITE_CONFIG.productName.uk}`,
  description: 'Запитана сторінка не існує або була перенесена. Поверніться на головну або перейдіть до контактів TechBIT.',
  robots: { index: false, follow: true },
};

export default function GlobalNotFound() {
  return (
    <html lang="uk" className={plexSans.variable}>
      <body className="flex min-h-screen flex-col">
        <SiteHeader locale="uk" />

        <main className="mx-auto flex w-full max-w-4xl flex-1 flex-col justify-center px-4 py-20 sm:px-6">
          <div className="surface-card rounded-2xl p-8 sm:p-12">
            <p className="text-sm font-semibold uppercase tracking-wider text-[#c2410c]">
              Помилка 404
            </p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#141920] sm:text-4xl">
              Такої сторінки на сайті немає
            </h1>
            <p className="mt-4 max-w-xl text-base text-[#475261]">
              Можливо, посилання застаріло або в адресі є одрук. Поверніться на головну сторінку або зв’яжіться з нами напряму.
            </p>

            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                href="/"
                className="btn-press inline-flex min-h-[46px] items-center justify-center rounded-lg bg-[#c2410c] px-5 py-2.5 text-[15px] font-semibold text-white hover:bg-[#9a3412]"
              >
                На головну
              </Link>
              <Link
                href="/kontakty/"
                className="btn-press inline-flex min-h-[46px] items-center justify-center rounded-lg border border-[#c8c3b8] bg-white px-5 py-2.5 text-[15px] font-semibold text-[#141920] hover:bg-[#f0eee8]"
              >
                Контакти
              </Link>
              <Link
                href="/en/"
                hrefLang="en"
                className="btn-press inline-flex min-h-[46px] items-center justify-center rounded-lg border border-[#c8c3b8] bg-white px-5 py-2.5 text-[15px] font-semibold text-[#141920] hover:bg-[#f0eee8]"
              >
                English Home
              </Link>
            </div>
          </div>
        </main>

        <SiteFooter locale="uk" />
      </body>
    </html>
  );
}
