import { IBM_Plex_Sans } from 'next/font/google';

/**
 * Шрифт із кириличною підмножиною та рівно двома накресленнями (розділ 12 плану).
 */
export const plexSans = IBM_Plex_Sans({
  subsets: ['latin', 'cyrillic'],
  weight: ['400', '600'],
  display: 'swap',
  variable: '--font-plex',
});
