'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import s from './PriceReel.module.css';

type Phase = 'rest' | 'armed' | 'spin';

/** Digits that pass by before a reel stops; later reels run longer. */
const TURN = 14;

/** Reel from top to bottom: one spare digit, the final one, then the ones that roll past. */
function strip(digit: number, index: number) {
  const length = TURN + index * 3;
  return Array.from({ length: length + 2 }, (_, i) => (((digit + 1 - i) % 10) + 10) % 10).join('\n');
}

/**
 * A figure whose digits spin like slot-machine reels once, when it scrolls into view.
 * The server sends plain text, and plain text is what stays when the reels stop. With
 * reduced motion, or when the figure is already on screen at load, nothing moves.
 */
export function PriceReel({ value }: { value: string }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const [phase, setPhase] = useState<Phase>('rest');

  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let armed = false;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry) return;
        if (!entry.isIntersecting) {
          // Above the viewport (a restored scroll position) there is nothing to play.
          if (entry.boundingClientRect.top > 0) {
            armed = true;
            setPhase('armed');
          }
          return;
        }
        observer.disconnect();
        if (armed) setPhase('spin');
      },
      { rootMargin: '0px 0px -12% 0px' }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  if (phase === 'rest') return <span ref={ref}>{value}</span>;

  const lastReel = value.replace(/\D/g, '').length - 1;
  let reel = -1;

  return (
    <span ref={ref}>
      <span className="sr-only">{value}</span>
      <span aria-hidden="true">
        {value.split(/(\s+)/).map((word, w) =>
          /^\s*$/.test(word) ? (
            word
          ) : (
            <span key={w} className={s.word}>
              {[...word].map((char, c) => {
                if (!/\d/.test(char)) return char;
                reel += 1;
                const index = reel;
                return (
                  <span key={c} className={s.window}>
                    <span
                      className={s.reel}
                      data-spin={phase === 'spin'}
                      style={{ '--steps': TURN + index * 3, '--i': index } as CSSProperties}
                      onAnimationEnd={index === lastReel ? () => setPhase('rest') : undefined}
                    >
                      {strip(Number(char), index)}
                    </span>
                  </span>
                );
              })}
            </span>
          )
        )}
      </span>
    </span>
  );
}
