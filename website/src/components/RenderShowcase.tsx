'use client';

import { useEffect, useRef, useState } from 'react';
import { MEDIA, type Locale } from '@/lib/site-config';
import { PauseIcon, PlayIcon } from './Icons';

interface RenderShowcaseProps {
  variant: 'truck360' | 'truckZoom';
  locale: Locale;
  priority?: boolean;
  caption?: string;
  showLegend?: boolean;
  /** Datasheet figure label, e.g. "Рисунок 1." */
  figureLabel?: string;
  /** Autoplay when in view on wide screens. Off by default for the heavy close-up clip. */
  autoPlay?: boolean;
}

export function RenderShowcase({
  variant,
  locale,
  priority = false,
  caption,
  showLegend = true,
  figureLabel,
  autoPlay = variant === 'truck360',
}: RenderShowcaseProps) {
  const asset = MEDIA[variant];
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [userPaused, setUserPaused] = useState(false);
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updatePreference = () => {
      setPrefersReducedMotion(mq.matches);
      if (mq.matches && videoRef.current) {
        videoRef.current.pause();
        setIsPlaying(false);
      }
    };
    updatePreference();
    mq.addEventListener('change', updatePreference);
    return () => mq.removeEventListener('change', updatePreference);
  }, []);

  useEffect(() => {
    const video = videoRef.current;
    const container = containerRef.current;
    if (!video || !container || prefersReducedMotion || userPaused || !autoPlay) return;
    // Phones and data-saver connections get the poster and a Play button instead of autoplay.
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (window.matchMedia('(max-width: 767px)').matches || connection?.saveData) return;

    const tryPlay = () => {
      const playPromise = video.play();
      if (playPromise !== undefined) {
        playPromise
          .then(() => setIsPlaying(true))
          .catch(() => setIsPlaying(false));
      }
    };

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        if (entry.isIntersecting) {
          tryPlay();
        } else {
          video.pause();
          setIsPlaying(false);
        }
      },
      { threshold: 0.2 }
    );

    observer.observe(container);
    return () => observer.disconnect();
  }, [prefersReducedMotion, userPaused, autoPlay]);

  const togglePlayback = () => {
    const video = videoRef.current;
    if (!video) return;

    if (video.paused) {
      setUserPaused(false);
      video
        .play()
        .then(() => setIsPlaying(true))
        .catch(() => setIsPlaying(false));
    } else {
      setUserPaused(true);
      video.pause();
      setIsPlaying(false);
    }
  };

  const defaultCaption =
    locale === 'uk'
      ? variant === 'truck360'
        ? 'Огляд розміщення WheelGuard на автопоїзді: контроль коліс тягача й напівпричепа та екран у кабіні водія.'
        : 'Захищене розміщення бортового блоку WheelGuard на рамі зі штатним живленням 24 В.'
      : variant === 'truck360'
        ? 'WheelGuard full-rig overview: continuous wheel monitoring across tractor and semi-trailer with a cab display.'
        : 'Protected chassis-mounted WheelGuard unit running on standard 24V vehicle power.';

  const playLabel =
    locale === 'uk'
      ? isPlaying
        ? 'Пауза 3D-анімації'
        : 'Відтворити 3D-анімацію'
      : isPlaying
        ? 'Pause 3D render'
        : 'Play 3D render';

  const legendItems =
    locale === 'uk'
      ? variant === 'truck360'
        ? [
            { dot: 'bg-accent-on-dark', text: 'Точки контролю на колесах' },
            { dot: 'bg-node-module-on-dark', text: 'Бортові блоки на рамі' },
            { dot: 'bg-node-cab-on-dark', text: 'Дисплей у кабіні 3.5″' },
          ]
        : [
            { dot: 'bg-node-module-on-dark', text: 'Герметичний бортовий блок' },
            { dot: 'bg-accent-on-dark', text: 'Захищене підключення вузлів' },
            { dot: 'bg-node-link-on-dark', text: 'Бездротовий зв’язок із кабіною' },
          ]
      : variant === 'truck360'
        ? [
            { dot: 'bg-accent-on-dark', text: 'Monitored wheel positions' },
            { dot: 'bg-node-module-on-dark', text: 'Chassis onboard units' },
            { dot: 'bg-node-cab-on-dark', text: '3.5″ cab display' },
          ]
        : [
            { dot: 'bg-node-module-on-dark', text: 'Sealed onboard unit' },
            { dot: 'bg-accent-on-dark', text: 'Protected wheel-end connections' },
            { dot: 'bg-node-link-on-dark', text: 'Wireless link to cab' },
          ];

  return (
    <figure ref={containerRef}>
      <div className="border border-ink bg-black text-white">
        <div className="relative aspect-[16/9] w-full bg-black">
          <video
            ref={videoRef}
            suppressHydrationWarning
            className="h-full w-full object-cover"
            width={asset.width}
            height={asset.height}
            poster={asset.posterUrl}
            muted
            loop
            playsInline
            preload={priority ? 'metadata' : 'none'}
            aria-label={caption ?? defaultCaption}
            onPlay={() => setIsPlaying(true)}
            onPause={() => setIsPlaying(false)}
          >
            <source src={asset.videoUrl} type="video/mp4" />
          </video>

          <button
            type="button"
            onClick={togglePlayback}
            aria-label={playLabel}
            aria-pressed={isPlaying}
            className="pressable absolute right-3 top-3 inline-flex h-11 min-w-11 items-center justify-center gap-2 border border-white/40 bg-black/85 px-3.5 text-xs font-bold text-white hover:bg-white hover:text-ink"
          >
            {isPlaying ? <PauseIcon size={14} /> : <PlayIcon size={14} />}
            <span className="hidden sm:inline">
              {locale === 'uk' ? (isPlaying ? 'Пауза' : 'Відтворити') : isPlaying ? 'Pause' : 'Play'}
            </span>
          </button>
        </div>

        {showLegend && (
          <ul className="flex flex-wrap gap-x-5 gap-y-1.5 border-t border-white/15 px-3.5 py-2.5 text-xs text-slate-200">
            {legendItems.map((item) => (
              <li key={item.text} className="inline-flex items-center gap-1.5">
                <span className={`h-2 w-2 shrink-0 ${item.dot}`} aria-hidden="true" />
                <span>{item.text}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <figcaption className="ds-caption mt-2.5 text-center">
        {figureLabel && <b>{figureLabel} </b>}
        {caption ?? defaultCaption}
      </figcaption>
    </figure>
  );
}
