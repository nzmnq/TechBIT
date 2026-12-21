'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { CONTACTS, getLocaleSwitchHref, type Locale, type NavItem } from '@/lib/site-config';
import { ArrowRightIcon, PhoneIcon, TelegramIcon } from './Icons';

interface MobileNavProps {
  locale: Locale;
  items: readonly NavItem[];
}

/**
 * Menu below the sticky header, up to `xl`. The header and its button stay in place, so
 * the same button opens and closes it.
 */
export function MobileNav({ locale, items }: MobileNavProps) {
  const [isOpen, setIsOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const pathname = usePathname() || '/';
  const uk = locale === 'uk';
  const home = uk ? '/' : '/en/';
  const person = uk ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn;
  const links = [{ href: home, label: uk ? 'Головна' : 'Home' }, ...items];
  const close = () => setIsOpen(false);

  useEffect(() => {
    setIsOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setIsOpen(false);
      buttonRef.current?.focus();
    };
    // The page behind must not scroll or take focus while the menu covers it.
    const covered = document.querySelectorAll<HTMLElement>('#main-content, body > footer');
    covered.forEach((el) => (el.inert = true));
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const wide = window.matchMedia('(min-width: 80rem)');
    wide.addEventListener('change', close);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      covered.forEach((el) => (el.inert = false));
      document.body.style.overflow = prevOverflow;
      wide.removeEventListener('change', close);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isOpen]);

  const bar =
    'absolute left-[11px] h-0.5 w-[22px] bg-white transition-transform duration-200 ease-out motion-reduce:transition-none';

  return (
    <div className="xl:hidden">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        aria-controls="site-menu"
        aria-label={
          uk
            ? isOpen
              ? 'Закрити меню'
              : 'Відкрити меню'
            : isOpen
              ? 'Close menu'
              : 'Open menu'
        }
        className="pressable relative block h-11 w-11 bg-ink hover:bg-ink-hover focus-visible:outline-white"
      >
        <span className={`${bar} top-[17px] ${isOpen ? 'translate-y-1 rotate-45' : ''}`} />
        <span className={`${bar} top-[25px] ${isOpen ? '-translate-y-1 -rotate-45' : ''}`} />
      </button>

      <div
        id="site-menu"
        inert={!isOpen}
        className={`surface-obsidian fixed inset-x-0 bottom-0 top-[66px] flex flex-col overflow-y-auto overscroll-contain transition-[opacity,transform,visibility] duration-200 ease-out motion-reduce:transition-none ${
          isOpen ? 'visible opacity-100' : 'invisible -translate-y-2 opacity-0'
        }`}
      >
        <nav aria-label={uk ? 'Меню' : 'Menu'} className="mx-auto w-full max-w-6xl flex-1 px-4 pt-2 sm:px-6 lg:px-8">
          <ul className="divide-y divide-white/15">
            {links.map((item) => {
              const active = item.href === home ? pathname === home : pathname.startsWith(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={close}
                    aria-current={active ? 'page' : undefined}
                    className={`flex min-h-14 items-center justify-between gap-4 text-2xl font-extrabold tracking-tight focus-visible:outline-white ${
                      active ? 'text-accent-on-dark' : 'text-white hover:text-accent-on-dark'
                    }`}
                  >
                    {item.label}
                    <ArrowRightIcon size={18} className="shrink-0 opacity-60" />
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="mx-auto w-full max-w-6xl px-4 pb-[max(1.25rem,env(safe-area-inset-bottom))] pt-5 sm:px-6 lg:px-8">
          <a
            href={CONTACTS.phoneHref}
            className="pressable flex min-h-14 items-center gap-3 bg-white px-4 text-ink hover:bg-accent-tint focus-visible:outline-white"
          >
            <PhoneIcon size={20} className="shrink-0 text-accent-text" />
            <span className="flex flex-col leading-tight">
              <span className="text-xs font-semibold text-ink-secondary">{person}</span>
              <span className="font-mono text-base font-bold tabular-nums">{CONTACTS.phoneDisplay}</span>
            </span>
          </a>
          <div className="mt-2.5 grid grid-cols-2 gap-2.5">
            <a
              href={CONTACTS.telegramHref}
              target="_blank"
              rel="noopener noreferrer"
              className="pressable btn btn-on-dark focus-visible:outline-white"
            >
              <TelegramIcon size={16} />
              Telegram
            </a>
            <Link
              href={getLocaleSwitchHref(pathname, locale)}
              hrefLang={uk ? 'en' : 'uk'}
              className="pressable btn btn-on-dark focus-visible:outline-white"
            >
              {uk ? 'English' : 'Українська'}
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
