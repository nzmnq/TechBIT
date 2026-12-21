import { CONTACTS, TEAM_MEMBERS } from '@/lib/site-config';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/contact/',
  title: 'Contact TechBIT — WheelGuard Sales & Fleet Quotes',
  description:
    'Contact the TechBIT team (Lviv, Ukraine) for WheelGuard fleet quotes: +380 (96) 923-04-68, Telegram @Techbitcorp, Viber, and techbit.corp@gmail.com.',
});

export default function EnContactPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Home', path: '/en/' },
          { name: 'Contact', path: '/en/contact/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Home', href: '/en/' }, { name: 'Contact' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Contact TechBIT (WheelGuard)
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-secondary sm:text-lg">
          No lead forms or call centers. Call or message us directly by phone, Telegram, Viber, or email to discuss your fleet’s tractor/trailer layout and pricing on request.
        </p>
      </header>

      <div className="mt-10 grid gap-6 lg:grid-cols-12">
        <section className="surface-card rounded-none p-6 sm:p-8 lg:col-span-7">
          <h2 className="text-xl font-semibold text-ink">Primary contact</h2>
          <dl className="mt-5 divide-y divide-ink/8 text-sm">
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Contact person</dt>
              <dd className="font-semibold text-ink sm:col-span-2">{CONTACTS.contactPersonEn}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Location</dt>
              <dd className="text-ink sm:col-span-2">{CONTACTS.locationEn}</dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Phone / Viber</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.phoneHref}
                  title={`Call ${CONTACTS.contactPersonEn} (${CONTACTS.phoneDisplay})`}
                  className="tabular-nums text-base font-semibold text-accent-text hover:text-accent"
                >
                  {CONTACTS.phoneDisplay}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Telegram</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.telegramHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-semibold text-ink underline hover:text-accent-text"
                >
                  {CONTACTS.telegramHandle}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Email</dt>
              <dd className="sm:col-span-2">
                <a
                  href={CONTACTS.emailHref}
                  className="font-semibold text-ink underline hover:text-accent-text"
                >
                  {CONTACTS.email}
                </a>
              </dd>
            </div>
            <div className="grid gap-1 py-3.5 sm:grid-cols-3">
              <dt className="font-semibold text-ink-muted">Pricing</dt>
              <dd className="text-ink-secondary sm:col-span-2">
                Price on request based on tractor count, semi-trailer count, and axle configuration.
              </dd>
            </div>
          </dl>

          <div className="mt-6 border-t border-ink/8 pt-6">
            <ContactActions locale="en" />
          </div>
        </section>

        <aside className="space-y-4 lg:col-span-5">
          <div className="surface-card rounded-none p-6">
            <h2 className="text-lg font-semibold text-ink">Helpful details for a fast quote</h2>
            <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm text-ink-secondary">
              <li>Number of tractors and semi-trailers in scope.</li>
              <li>Typical axle layout (e.g., 2-axle tractor + 3-axle trailer with lift axle).</li>
              <li>Whether trailers are swapped across tractors regularly.</li>
              <li>Whether dispatcher location alerts are required.</li>
            </ol>
          </div>

          <div className="surface-card rounded-none p-6">
            <h2 className="text-lg font-semibold text-ink">Founding team</h2>
            <ul className="mt-3 space-y-2.5 text-sm text-ink-secondary">
              {TEAM_MEMBERS.map((m) => (
                <li key={m.id} className="flex flex-col">
                  <span className="font-semibold text-ink">{m.nameEn}</span>
                  <span className="text-xs text-ink-muted">{m.roleEn}</span>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}
