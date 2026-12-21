import { RENDER_NOTE, type Locale } from '@/lib/site-config';
import type { StageImage } from '@/lib/stage-shots';

interface RenderFigureProps {
  image: StageImage;
  locale: Locale;
  alt: string;
  caption: string;
}

/** One stage render in a black frame, for pages without the black stage. */
export function RenderFigure({ image, locale, alt, caption }: RenderFigureProps) {
  return (
    <figure>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={`/media/stage/${image}-1920.webp`}
        srcSet={`/media/stage/${image}-960.webp 960w, /media/stage/${image}-1920.webp 1920w`}
        sizes="(min-width: 1024px) 640px, 100vw"
        width={1920}
        height={1080}
        alt={alt}
        loading="lazy"
        decoding="async"
        className="block h-auto w-full border border-ink bg-obsidian"
      />
      <figcaption className="ds-caption mt-2.5 text-center">
        {caption}
        <span className="mt-1 block text-ink-muted">{RENDER_NOTE[locale]}</span>
      </figcaption>
    </figure>
  );
}
