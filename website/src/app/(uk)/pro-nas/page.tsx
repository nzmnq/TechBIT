import Link from 'next/link';
import { TEAM_MEMBERS } from '@/lib/site-config';
import {
  buildBreadcrumbJsonLd,
  buildPageMetadata,
  buildTeamPersonsJsonLd,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { TeamCard } from '@/components/TeamCard';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/pro-nas/',
  title: 'Команда TechBIT — розробники WheelGuard у Львові',
  description:
    'Хто створює систему контролю гальм, коліс і підшипників WheelGuard у Львові: Назарій Доскочинський, Тарас Недовіз і Матвій Івков. Прямі інженерні контакти.',
});

export default function TeamUkPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Головна', path: '/' },
            { name: 'Команда', path: '/pro-nas/' },
          ]),
          buildTeamPersonsJsonLd('uk'),
        ]}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Команда TechBIT' }]} />

      <header className="max-w-3xl">
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          TechBIT • Львів, Україна
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Інженерна команда, яка розробляє WheelGuard
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          <strong className="font-semibold text-[#11161C]">TechBIT</strong> — українська інженерна команда зі Львова. Ми проєктуємо апаратну частину, алгоритми парного порівняння осей та кабінний інтерфейс WheelGuard з орієнтацією на реальні умови українських і європейських вантажоперевезень.
        </p>
      </header>

      <section aria-labelledby="founders-heading" className="mt-10">
        <h2 id="founders-heading" className="sr-only">
          Учасники команди TechBIT
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          {TEAM_MEMBERS.map((member) => (
            <TeamCard key={member.id} member={member} locale="uk" />
          ))}
        </div>
      </section>

      <section aria-labelledby="principles-heading" className="mt-12 grid gap-4 md:grid-cols-3">
        {[
          {
            title: 'Орієнтація на реальні СТО й маршрути',
            body: 'Архітектура «1 рамний модуль на 4 колеса» та бездротове перечеплення причепа з’явилися після розмов із механіками й перевізниками про те, що реально ламається на трасі.',
          },
          {
            title: 'Жодних вигаданих обіцянок',
            body: 'Система не підміняє регламентне обслуговування ходової. Її завдання — вчасно й точно попередити водія та диспетчера про аномальний нагрів і вібрацію конкретного колеса.',
          },
          {
            title: 'Прямий зв’язок без посередників',
            body: 'Із технічними питаннями, підбором комплектації та доробками під специфічний парк ви спілкуєтеся безпосередньо з розробниками системи.',
          },
        ].map((item) => (
          <article key={item.title} className="surface-card rounded-2xl p-6">
            <h3 className="text-base font-semibold text-[#11161C]">{item.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">{item.body}</p>
          </article>
        ))}
      </section>

      <section className="mt-12 surface-card rounded-[20px] p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold text-[#11161C]">Зв’яжіться з нами напряму</h2>
            <p className="mt-1 text-sm text-[#3F4B5B]">
              Готові відповісти на технічні питання, показати архітектуру й розрахувати комплектацію під ваш парк.
            </p>
          </div>
          <Link
            href="/kontakty/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
          >
            <span>Сторінка контактів</span>
            <ArrowRightIcon size={15} />
          </Link>
        </div>
        <div className="mt-5">
          <ContactActions locale="uk" />
        </div>
      </section>
    </div>
  );
}
