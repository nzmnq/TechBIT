import { buildMetadata, getBreadcrumbJsonLd, getTeamPersonsJsonLd } from '@/lib/seo';
import { SITE_CONFIG, TEAM_MEMBERS } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { TeamCard } from '@/components/TeamCard';
import { ContactActions } from '@/components/ContactActions';
import { MapPinIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/pro-nas/',
  title: `Команда ${SITE_CONFIG.teamName} — хто створює систему ${SITE_CONFIG.productName.uk}`,
  description:
    'Команда TechBIT зі Львова: Назарій Доскочинський, Тарас Недовіз і Матвій Івков. Хто відповідає за чотириколісні модулі 12/24 В, кабінний прилад, алгоритми й корпуси.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Команда', path: '/pro-nas/' },
];

export default function TeamUkPage() {
  const personsJsonLd = getTeamPersonsJsonLd('uk');

  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      {personsJsonLd.map((person) => (
        <JsonLd key={person.name} data={person} />
      ))}

      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            <MapPinIcon className="h-4 w-4 shrink-0" />
            <span>{SITE_CONFIG.teamName} · {SITE_CONFIG.city.uk}</span>
          </div>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Команда, яка стоїть за системою {SITE_CONFIG.productName.uk}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            Ми — невелика інженерна команда зі Львова. Самі проєктуємо чотириколісні модулі для рами тягача й причепа, прилад із 3,5-дюймовим екраном для кабіни, алгоритми порівняння пар коліс і герметичні корпуси, а також напряму спілкуємося з власниками парків і механіками.
          </p>
        </header>

        <section aria-labelledby="members-heading" className="mt-10">
          <h2 id="members-heading" className="sr-only">
            Учасники команди TechBIT
          </h2>
          <div className="grid gap-6 md:grid-cols-3">
            {TEAM_MEMBERS.map((member) => (
              <TeamCard key={member.id} member={member} locale="uk" />
            ))}
          </div>
        </section>

        <section aria-labelledby="principles-heading" className="mt-12 grid gap-5 md:grid-cols-3">
          <h2 id="principles-heading" className="sr-only">
            Як ми працюємо
          </h2>
          <div className="surface-card rounded-2xl p-6">
            <h3 className="text-base font-semibold text-[#141920]">Без зайвих обіцянок</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Ми прямо кажемо, що система вимірює температуру й вібрацію та попереджає водія, а не замінює регулярне обслуговування гальм і підшипників у гаражі.
            </p>
          </div>
          <div className="surface-card rounded-2xl p-6">
            <h3 className="text-base font-semibold text-[#141920]">Менше блоків — вища надійність</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Замість окремих плат на кожній балці та зайвих шлюзів ми звели контроль чотирьох коліс в один модуль на рамі, а зв’язок із власником — в одну SIM-картку в кабінному приладі.
            </p>
          </div>
          <div className="surface-card rounded-2xl p-6">
            <h3 className="text-base font-semibold text-[#141920]">Прямий контакт без посередників</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Ви спілкуєтеся безпосередньо з тими, хто проєктував і збирав систему. Питання щодо монтажу й комплектації вирішуються в одній розмові.
            </p>
          </div>
        </section>

        <section className="mt-12 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">
            Поговорити з командою напряму
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            На зв’язку {SITE_CONFIG.contact.personName.uk}. Працюємо у Львові, спілкуємося з перевізниками з усієї України.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement="team_uk" tone="dark" showPhoneNumber />
          </div>
        </section>
      </div>
    </>
  );
}
