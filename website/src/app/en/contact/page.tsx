import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ContactActions } from '@/components/ContactActions';
import { MailIcon, MapPinIcon, PhoneIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'en',
  path: '/en/contact/',
  title: `Contact ${SITE_CONFIG.teamName} — ${SITE_CONFIG.productName.en}`,
  description: `Direct contact for Osovyk by TechBIT in Lviv, Ukraine: ${SITE_CONFIG.contact.personName.en} via phone, email, Telegram, or Viber.`,
});

const BREADCRUMBS = [
  { name: 'Home', path: '/en/' },
  { name: 'Contact', path: '/en/contact/' },
];

export default function ContactEnPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="en" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Contact
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Get in touch with {SITE_CONFIG.teamName}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            No contact forms or ticketing queues. Call, email, or message us directly for fleet inquiries, grant evaluations, or investment conversations.
          </p>
        </header>

        <section className="surface-elevated mt-10 rounded-2xl p-6 sm:p-8">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Direct point of contact
          </p>
          <h2 className="mt-2 text-2xl font-semibold text-[#141920]">
            {SITE_CONFIG.contact.personName.en}
          </h2>
          <p className="mt-1 text-sm text-[#5d6878]">
            {SITE_CONFIG.contact.personRole.en}
          </p>

          <dl className="mt-6 space-y-4 border-y border-[#ece9e1] py-5 text-[15px]">
            <div className="flex items-start gap-3">
              <PhoneIcon className="mt-0.5 h-5 w-5 shrink-0 text-[#c2410c]" />
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                  Phone
                </dt>
                <dd className="mt-0.5">
                  <a
                    href={SITE_CONFIG.contact.phoneHref}
                    className="text-lg font-semibold text-[#141920] hover:text-[#c2410c]"
                  >
                    {SITE_CONFIG.contact.phoneDisplay}
                  </a>
                </dd>
              </div>
            </div>

            <div className="flex items-start gap-3">
              <MailIcon className="mt-0.5 h-5 w-5 shrink-0 text-[#c2410c]" />
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                  Email
                </dt>
                <dd className="mt-0.5">
                  <a
                    href={`mailto:${SITE_CONFIG.contact.email}`}
                    className="font-semibold text-[#1e3a5f] underline decoration-[#cbd5e1] underline-offset-4 hover:text-[#c2410c]"
                  >
                    {SITE_CONFIG.contact.email}
                  </a>
                </dd>
              </div>
            </div>

            <div className="flex items-start gap-3">
              <MapPinIcon className="mt-0.5 h-5 w-5 shrink-0 text-[#c2410c]" />
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                  Location
                </dt>
                <dd className="mt-0.5 font-semibold text-[#141920]">
                  {SITE_CONFIG.city.en}
                </dd>
              </div>
            </div>
          </dl>

          <div className="mt-6">
            <ContactActions locale="en" placement="en_contact_page" />
          </div>
          <p className="mt-4 text-xs text-[#5d6878]">
            Pricing: Price on request, tailored to the number of 4-wheel modules and fleet configuration.
          </p>
        </section>
      </div>
    </>
  );
}
