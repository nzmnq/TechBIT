import { Unbounded } from 'next/font/google';

/** Headline face of the black stage. Imported only there, so other pages never load it. */
export const displayFont = Unbounded({
  subsets: ['latin', 'cyrillic'],
  weight: '800',
  display: 'swap',
  variable: '--font-unbounded',
});
