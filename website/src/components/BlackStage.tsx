'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { Locale } from '@/lib/site-config';
import { displayFont } from '@/lib/display-font';
import { shotNote, type StageShot } from '@/lib/stage-shots';
import s from './BlackStage.module.css';

interface BlackStageProps {
  /** Headline lines. */
  title: readonly string[];
  /** Ending of the last headline line, set in heat orange. */
  hot: string;
  lead: ReactNode;
  /** Buttons or links under the lead. */
  actions?: ReactNode;
  /** Small source line in the corner of the black part. */
  note?: string;
  locale: Locale;
  shots: readonly StageShot[];
}

/**
 * Paper headline above a black stage. On wide screens the stage stays pinned while
 * scrolling (or a click in the list) cross-fades the shots; on phones the shots are a
 * swipe row with number tabs, on tablets a plain grid. The layout is decided in CSS only.
 */
export function BlackStage({ title, hot, lead, actions, note, locale, shots }: BlackStageProps) {
  const trackRef = useRef<HTMLElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const listRef = useRef<HTMLOListElement | null>(null);
  const [active, setActive] = useState(0);
  const count = shots.length;

  /** Scroll distance of the pinned stretch; 0 when the stage is a plain feed. */
  const measure = () => {
    const track = trackRef.current;
    const stage = stageRef.current;
    if (!track || !stage) return null;
    const css = getComputedStyle(stage);
    if (css.position !== 'sticky') return null;
    const start = track.getBoundingClientRect().top + window.scrollY - parseFloat(css.top);
    return { start, range: track.offsetHeight - stage.offsetHeight };
  };

  useEffect(() => {
    let raf = 0;
    const update = () => {
      raf = 0;
      const m = measure();
      if (!m || m.range <= 0) return;
      const progress = (window.scrollY - m.start) / m.range;
      setActive(Math.min(count - 1, Math.max(0, Math.floor(progress * count))));
    };
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(update);
    };
    const list = listRef.current;
    const onSwipe = () => {
      if (!list || !list.clientWidth) return;
      setActive(Math.min(count - 1, Math.round(list.scrollLeft / list.clientWidth)));
    };
    schedule();
    list?.addEventListener('scroll', onSwipe, { passive: true });
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    return () => {
      cancelAnimationFrame(raf);
      list?.removeEventListener('scroll', onSwipe);
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
    };
  }, [count]);

  const goTo = (index: number) => {
    const m = measure();
    // Smoothness follows the site's scroll-behavior, which respects reduced motion.
    if (m) {
      window.scrollTo({ top: m.start + ((index + 0.5) / count) * m.range });
      return;
    }
    const list = listRef.current;
    list?.scrollTo({ left: index * list.clientWidth });
  };

  return (
    <section ref={trackRef} className={`${s.track} ${displayFont.variable}`}>
      <div ref={stageRef} className={s.stage}>
        <div className={s.head}>
          <h1 className={s.title}>
            {title.map((line, i) => (
              <span key={line}>
                {line} {i === title.length - 1 && <em>{hot}</em>}
              </span>
            ))}
          </h1>
          <div>
            <p className={s.lead}>{lead}</p>
            {actions && <div className={s.actions}>{actions}</div>}
          </div>
        </div>

        <div className={s.scene}>
          <ol ref={listRef} className={s.list}>
            {shots.map((shot, i) => (
              <li key={shot.image} className={s.shot} data-shot={shot.image} data-active={i === active}>
                <div className={s.window}>
                  <div className={s.frame}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={`/media/stage/${shot.image}-1920.webp`}
                      srcSet={`/media/stage/${shot.image}-960.webp 960w, /media/stage/${shot.image}-1920.webp 1920w`}
                      sizes="(min-width: 1200px) 80vw, 100vw"
                      width={1920}
                      height={1080}
                      alt={shot.alt}
                      loading={i === 0 ? 'eager' : 'lazy'}
                      fetchPriority={i === 0 ? 'high' : 'low'}
                      decoding="async"
                    />
                    <span
                      className={s.point}
                      data-side={shot.point.side}
                      style={{ left: `${shot.point.x}%`, top: `${shot.point.y}%` }}
                    >
                      <span className={s.tag}>{shot.point.label}</span>
                    </span>
                  </div>
                </div>

                <p className={s.disclaimer}>{shotNote(shot, locale)}</p>

                <div className={s.caption}>
                  <h2 className={s.name}>
                    <span className={s.plain}>{shot.title}</span>
                    <button
                      type="button"
                      className={s.pick}
                      aria-current={i === active ? 'step' : undefined}
                      onClick={() => goTo(i)}
                    >
                      <span className={s.num}>{String(i + 1).padStart(2, '0')}</span>
                      {shot.title}
                    </button>
                  </h2>
                  <p className={s.text}>{shot.text}</p>
                </div>
              </li>
            ))}
          </ol>
          <div className={s.tabs}>
            {shots.map((shot, i) => (
              <button
                key={shot.image}
                type="button"
                aria-label={shot.title}
                aria-current={i === active ? 'step' : undefined}
                onClick={() => goTo(i)}
              >
                {String(i + 1).padStart(2, '0')}
              </button>
            ))}
          </div>
          {note && (
            <p className={s.note} data-hidden={active > 0}>
              {note}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
