'use client';

import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  CONTACTS,
  getLocaleSwitchHref,
  type Locale,
  type NavItem,
} from '@/lib/site-config';
import { Wordmark } from './Wordmark';
import { CloseIcon, MenuIcon, PhoneIcon, TelegramIcon } from './Icons';

interface MobileNavProps {
  locale: Locale;
  items: readonly NavItem[];
}

export function MobileNav({ locale, items }: MobileNavProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const pathname = usePathname() || '/';
  const switchHref = getLocaleSwitchHref(pathname, locale);
  const person = locale === 'uk' ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn;

  useEffect(() => {
    setMounted(true);
  }, []);

  // Close drawer cleanly after route change completes so <Link> never unmounts mid-click
  useEffect(() => {
    setIsOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsOpen(false);
    };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isOpen]);

  const drawer =
    isOpen && mounted
      ? createPortal(
          <div
            id="mobile-nav-drawer"
            role="dialog"
            aria-modal="true"
            aria-label={locale === 'uk' ? 'Мобільна навігація' : 'Mobile navigation'}
            className="fixed inset-0 z-[100] flex h-[100dvh] w-screen flex-col bg-canvas overscroll-contain lg:hidden"
          >
            <div className="flex h-16 shrink-0 items-center justify-between bg-accent px-4 text-white">
              <Link
                href={locale === 'uk' ? '/' : '/en/'}
                className="inline-flex items-center text-white"
              >
                <Wordmark className="text-[25px]" hotClassName="text-ink" />
              </Link>
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                aria-label={locale === 'uk' ? 'Закрити меню' : 'Close menu'}
                className="pressable inline-flex h-11 w-11 items-center justify-center text-white ring-1 ring-inset ring-white/60"
              >
                <CloseIcon size={20} />
              </button>
            </div>

            <nav
              aria-label={locale === 'uk' ? 'Основне меню' : 'Main navigation'}
              className="flex-1 overflow-y-auto overscroll-contain px-4 py-5"
            >
              <ul className="space-y-1.5">
                <li>
                  <Link
                    href={locale === 'uk' ? '/' : '/en/'}
                    className={`pressable flex min-h-12 items-center rounded-xl px-4 text-base font-semibold ${
                      pathname === (locale === 'uk' ? '/' : '/en/')
                        ? 'bg-ink text-white'
                        : 'bg-white text-ink ring-1 ring-inset ring-hair'
                    }`}
                  >
                    {locale === 'uk' ? 'Головна' : 'Home'}
                  </Link>
                </li>
                {items.map((item) => {
                  const active =
                    pathname === item.href ||
                    (item.href !== '/' && item.href !== '/en/' && pathname.startsWith(item.href));
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        className={`pressable flex min-h-12 items-center rounded-xl px-4 text-base font-semibold ${
                          active
                            ? 'bg-ink text-white'
                            : 'bg-white text-ink ring-1 ring-inset ring-hair'
                        }`}
                      >
                        {item.label}
                      </Link>
                    </li>
                  );
                })}
              </ul>

              <div className="mt-6 space-y-2.5 border-t border-ink/10 pt-5">
                <a
                  href={CONTACTS.phoneHref}
                  title={
                    locale === 'uk'
                      ? `Подзвонити: ${person} (${CONTACTS.phoneDisplay})`
                      : `Call ${person} (${CONTACTS.phoneDisplay})`
                  }
                  aria-label={
                    locale === 'uk'
                      ? `Подзвонити: ${person} (${CONTACTS.phoneDisplay})`
                      : `Call ${person} (${CONTACTS.phoneDisplay})`
                  }
                  className="pressable btn btn-primary w-full py-2"
                >
                  <PhoneIcon size={16} className="shrink-0" />
                  <span className="flex flex-col text-left leading-tight">
                    <span className="text-[11px] font-semibold opacity-85">{person}</span>
                    <span className="font-mono text-sm tabular-nums">{CONTACTS.phoneDisplay}</span>
                  </span>
                </a>
                <div className="grid grid-cols-2 gap-2.5">
                  <a
                    href={CONTACTS.telegramHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="pressable flex min-h-12 items-center justify-center gap-2 bg-white ps-3.5 pe-4 text-sm font-semibold text-ink ring-1 ring-inset ring-ink"
                  >
                    <TelegramIcon size={16} />
                    <span>Telegram</span>
                  </a>
                  <Link
                    href={switchHref}
                    hrefLang={locale === 'uk' ? 'en' : 'uk'}
                    className="pressable flex min-h-12 items-center justify-center bg-white px-4 text-sm font-semibold text-ink ring-1 ring-inset ring-ink"
                  >
                    {locale === 'uk' ? 'English (EN)' : 'Українська (UA)'}
                  </Link>
                </div>
              </div>
            </nav>
          </div>,
          document.body
        )
      : null;

  return (
    <div className="lg:hidden">
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        aria-controls="mobile-nav-drawer"
        aria-label={
          locale === 'uk'
            ? isOpen
              ? 'Закрити меню навігації'
              : 'Відкрити меню навігації'
            : isOpen
              ? 'Close navigation menu'
              : 'Open navigation menu'
        }
        className="pressable inline-flex h-11 w-11 items-center justify-center text-white ring-1 ring-inset ring-white/60 hover:bg-white/10"
      >
        {isOpen ? <CloseIcon size={20} /> : <MenuIcon size={20} />}
      </button>
      {drawer}
    </div>
  );
}
