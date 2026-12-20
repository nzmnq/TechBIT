'use client';

import { useEffect, useRef, useState } from 'react';
import { MEDIA, type Locale } from '@/lib/site-config';
import { PauseIcon, PlayIcon } from './Icons';

interface RenderShowcaseProps {
  variant: 'truck360' | 'truckZoom';
  locale: Locale;
  priority?: boolean;
  eyebrow?: string;
  caption?: string;
  showLegend?: boolean;
}

export function RenderShowcase({
  variant,
  locale,
  priority = false,
  eyebrow,
  caption,
  showLegend = true,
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
    if (!video || !container || prefersReducedMotion || userPaused) return;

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
  }, [prefersReducedMotion, userPaused]);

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

  const defaultEyebrow =
    locale === 'uk'
      ? variant === 'truck360'
        ? '3D-огляд автопоїзда • 360°'
        : '3D-деталізація • рамний модуль на 4 колеса'
      : variant === 'truck360'
        ? '3D Full-Rig Overview • 360°'
        : '3D Close-Up • 4-Wheel Frame Module';

  const defaultCaption =
    locale === 'uk'
      ? variant === 'truck360'
        ? '8 контрольованих коліс (тягач + 2 робочі осі напівпричепа), 2 модулі на рамі та блок у кабіні.'
        : 'Монтаж герметичного модуля на рамі: 4 сенсорні лінії до ступиць, радіоантена та живлення 24 В.'
      : variant === 'truck360'
        ? '8 monitored wheel positions (tractor + 2 working trailer axles), 2 frame modules, and cab unit.'
        : 'Chassis-mounted 4-wheel module close-up: four hub sensor cables, radio antenna feed, and 24V power.';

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
            { dot: 'bg-[#FB923C]', text: 'Датчики на 8 колесах (температура + вібрація)' },
            { dot: 'bg-[#38BDF8]', text: '2 модулі на рамі (1 на 4 колеса) та антени' },
            { dot: 'bg-[#34D399]', text: 'Блок 3.5" у кабіні водія' },
          ]
        : [
            { dot: 'bg-[#34D399]', text: 'Плата 4-канального рамного модуля' },
            { dot: 'bg-[#FB923C]', text: '4 кабельні траси до колісних вузлів' },
            { dot: 'bg-[#38BDF8]', text: 'Виносна радіоантена та живлення' },
          ]
      : variant === 'truck360'
        ? [
            { dot: 'bg-[#FB923C]', text: '8 wheel sensors (temperature + vibration)' },
            { dot: 'bg-[#38BDF8]', text: '2 frame modules (1 per 4 wheels) & antennas' },
            { dot: 'bg-[#34D399]', text: '3.5" driver cab display unit' },
          ]
        : [
            { dot: 'bg-[#34D399]', text: '4-channel frame module board' },
            { dot: 'bg-[#FB923C]', text: '4 armored wheel-end sensor cables' },
            { dot: 'bg-[#38BDF8]', text: 'External wireless antenna & 24V feed' },
          ];

  return (
    <figure
      ref={containerRef}
      className="surface-dark rounded-[20px] p-2 text-white"
    >
      {/* Concentric inner frame: outer 20px - padding 8px = inner 12px */}
      <div className="media-outline-dark relative overflow-hidden rounded-xl bg-black">
        <div className="relative aspect-[16/9] w-full bg-black">
          <video
            ref={videoRef}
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

          {/* Subtle top-left technical badge */}
          <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded-lg bg-black/75 px-2.5 py-1.5 text-xs font-semibold tracking-wide text-slate-100 ring-1 ring-white/15 backdrop-blur-sm">
            <span
              className={`h-2 w-2 rounded-full ${isPlaying ? 'bg-[#34D399]' : 'bg-[#FB923C]'}`}
              aria-hidden="true"
            />
            <span>{eyebrow ?? defaultEyebrow}</span>
          </div>

          {/* Accessible Pause / Play button (>= 44x44px, WCAG 2.2.2 + better-ui press) */}
          <button
            type="button"
            onClick={togglePlayback}
            aria-label={playLabel}
            aria-pressed={isPlaying}
            className="pressable absolute bottom-3 right-3 inline-flex h-11 min-w-11 items-center justify-center gap-2 rounded-xl bg-black/80 px-3.5 text-xs font-semibold text-white ring-1 ring-white/20 backdrop-blur-sm hover:bg-white/15"
          >
            {isPlaying ? <PauseIcon size={14} /> : <PlayIcon size={14} />}
            <span className="hidden sm:inline">
              {locale === 'uk' ? (isPlaying ? 'Пауза' : 'Відтворити') : isPlaying ? 'Pause' : 'Play'}
            </span>
          </button>
        </div>
      </div>

      {/* Seamless dark footer bar with caption and color-coded legend */}
      <figcaption className="px-2.5 pb-1.5 pt-3">
        <p className="text-sm leading-relaxed text-slate-200">{caption ?? defaultCaption}</p>
        {showLegend && (
          <ul className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1.5 border-t border-white/10 pt-2.5 text-xs text-slate-300">
            {legendItems.map((item) => (
              <li key={item.text} className="inline-flex items-center gap-1.5">
                <span className={`h-2 w-2 shrink-0 rounded-full ${item.dot}`} aria-hidden="true" />
                <span>{item.text}</span>
              </li>
            ))}
          </ul>
        )}
      </figcaption>
    </figure>
  );
}
