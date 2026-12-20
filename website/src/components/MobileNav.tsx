'use client';

import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  BRAND,
  CONTACTS,
  getLocaleSwitchHref,
  type Locale,
  type NavItem,
} from '@/lib/site-config';
import { BrandMark, CloseIcon, MenuIcon, PhoneIcon, TelegramIcon } from './Icons';

interface MobileNavProps {
  locale: Locale;
  items: readonly NavItem[];
}

export function MobileNav({ locale, items }: MobileNavProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const pathname = usePathname() || '/';
  const switchHref = getLocaleSwitchHref(pathname, locale);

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
            className="fixed inset-0 z-[100] flex h-[100dvh] w-screen flex-col bg-[#F7F8FA] overscroll-contain lg:hidden"
          >
            <div className="flex h-16 shrink-0 items-center justify-between border-b border-[#11161C]/10 bg-white px-4">
              <Link
                href={locale === 'uk' ? '/' : '/en/'}
                className="inline-flex items-center gap-2.5 text-base font-semibold tracking-tight text-[#11161C]"
              >
                <BrandMark className="h-7 w-7" />
                <span>{BRAND.productName}</span>
              </Link>
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                aria-label={locale === 'uk' ? 'Закрити меню' : 'Close menu'}
                className="pressable inline-flex h-12 w-12 items-center justify-center rounded-xl text-[#11161C] ring-1 ring-[#11161C]/12"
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
                        ? 'bg-[#11161C] text-white'
                        : 'bg-white text-[#11161C] ring-1 ring-[#11161C]/8'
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
                            ? 'bg-[#11161C] text-white'
                            : 'bg-white text-[#11161C] ring-1 ring-[#11161C]/8'
                        }`}
                      >
                        {item.label}
                      </Link>
                    </li>
                  );
                })}
              </ul>

              <div className="mt-6 space-y-2.5 border-t border-[#11161C]/10 pt-5">
                <a
                  href={CONTACTS.phoneHref}
                  className="pressable flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#EA580C] ps-3.5 pe-4 text-sm font-semibold text-white"
                >
                  <PhoneIcon size={16} />
                  <span className="tabular-nums">{CONTACTS.phoneDisplay}</span>
                </a>
                <div className="grid grid-cols-2 gap-2.5">
                  <a
                    href={CONTACTS.telegramHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="pressable flex min-h-12 items-center justify-center gap-2 rounded-xl bg-white ps-3.5 pe-4 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12"
                  >
                    <TelegramIcon size={16} />
                    <span>Telegram</span>
                  </a>
                  <Link
                    href={switchHref}
                    hrefLang={locale === 'uk' ? 'en' : 'uk'}
                    className="pressable flex min-h-12 items-center justify-center rounded-xl bg-white px-4 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12"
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
        className="pressable inline-flex h-12 w-12 items-center justify-center rounded-xl text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#11161C]/5"
      >
        {isOpen ? <CloseIcon size={20} /> : <MenuIcon size={20} />}
      </button>
      {drawer}
    </div>
  );
}
