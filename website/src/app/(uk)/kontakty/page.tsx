import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ContactActions } from '@/components/ContactActions';
import { MailIcon, MapPinIcon, PhoneIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/kontakty/',
  title: `Контакти ${SITE_CONFIG.teamName} — дзвінок, Viber, Telegram`,
  description: `Прямий контакт команди TechBIT у Львові: ${SITE_CONFIG.contact.personName.uk}. Телефон, Viber, Telegram і пошта для запитань про систему ${SITE_CONFIG.productName.uk}.`,
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Контакти', path: '/kontakty/' },
];

export default function ContactUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Контакти
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Зв’язатися з командою {SITE_CONFIG.teamName}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            На сайті немає форм зворотного зв’язку — подзвоніть або напишіть у зручний месенджер. Так швидше й простіше відповісти на технічні питання та зорієнтувати по вартості.
          </p>
        </header>

        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          <section className="surface-elevated rounded-2xl p-6 sm:p-8 lg:col-span-7">
            <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
              Відповідає особисто
            </p>
            <h2 className="mt-2 text-2xl font-semibold text-[#141920]">
              {SITE_CONFIG.contact.personName.uk}
            </h2>
            <p className="mt-1 text-sm text-[#5d6878]">
              {SITE_CONFIG.contact.personRole.uk}
            </p>

            <dl className="mt-6 space-y-4 border-y border-[#ece9e1] py-5 text-[15px]">
              <div className="flex items-start gap-3">
                <PhoneIcon className="mt-0.5 h-5 w-5 shrink-0 text-[#c2410c]" />
                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                    Телефон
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
                    Електронна пошта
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
                    Місто
                  </dt>
                  <dd className="mt-0.5 font-semibold text-[#141920]">
                    {SITE_CONFIG.city.uk}
                  </dd>
                </div>
              </div>
            </dl>

            <div className="mt-6">
              <ContactActions locale="uk" placement="contact_page_uk" />
            </div>
          </section>

          <aside className="surface-card rounded-2xl p-6 sm:p-7 lg:col-span-5">
            <h2 className="text-lg font-semibold text-[#141920]">
              Що варто коротко назвати під час розмови
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-[#475261]">
              Це допоможе одразу зорієнтувати вас щодо комплектації й вартості (ціна за запитом):
            </p>
            <ul className="mt-4 list-disc space-y-2.5 pl-5 text-[15px] text-[#2d3642]">
              <li>Скільки тягачів і напівпричепів ви плануєте оснастити (1 модуль контролює 4 колеса).</li>
              <li>Скільки робочих осей на причепах і чи є підйомна вісь.</li>
              <li>Чи часто перечіплюєте причепи між різними тягачами.</li>
              <li>Чи маєте власний гараж або знайоме СТО для монтажу.</li>
            </ul>
          </aside>
        </div>
      </div>
    </>
  );
}
