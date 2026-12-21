import { READINGS_NOTE, RENDER_NOTE, type Locale } from './site-config';

/**
 * Shots for the black stage. To swap a render, replace the two files
 * /media/stage/<image>-1920.webp and <image>-960.webp (16:9, transparent background)
 * and, if the subject moved, its `point` below. How a shot is framed on the stage lives
 * in BlackStage.module.css under [data-shot='<image>'].
 */
export type StageImage = 'rig' | 'module' | 'wheel' | 'cab' | 'trailer';

export interface StageShot {
  image: StageImage;
  alt: string;
  title: string;
  text: string;
  /** The render shows temperatures or other readings, so the note under it says they are illustrative. */
  readings?: boolean;
  /** Callout: position in % of the 16:9 image, and which way its line runs. */
  point: { x: number; y: number; side: 'up' | 'down'; label: string };
}

const POINTS: Record<StageImage, Omit<StageShot['point'], 'label'>> = {
  rig: { x: 78.2, y: 83.5, side: 'down' },
  module: { x: 66, y: 25, side: 'up' },
  wheel: { x: 52.2, y: 34, side: 'up' },
  cab: { x: 58, y: 25.5, side: 'up' },
  trailer: { x: 47, y: 35.5, side: 'up' },
};

const WITH_READINGS: readonly StageImage[] = ['rig', 'cab'];

const shot = (image: StageImage, title: string, text: string, label: string, alt: string): StageShot => ({
  image,
  title,
  text,
  alt,
  readings: WITH_READINGS.includes(image),
  point: { ...POINTS[image], label },
});

/** The note under a shot. */
export const shotNote = (s: StageShot, locale: Locale) =>
  s.readings ? `${RENDER_NOTE[locale]} ${READINGS_NOTE[locale]}` : RENDER_NOTE[locale];

export const STAGE_SHOTS: Record<Locale, readonly StageShot[]> = {
  uk: [
    shot('rig', 'Огляд автопоїзда', 'Точки контролю на колесах тягача й напівпричепа.', 'Вісь 3 · 39 °C · норма', 'Прозора модель тягача з напівпричепом і точками контролю'),
    shot('module', 'Блок 24 В на рамі', 'Живлення від бортової мережі, без перешкод на шиномонтажі.', 'Живлення · 24 В', 'Бортовий блок WheelGuard, закріплений на рамі'),
    shot('wheel', 'Контроль біля колеса', 'Без батарейок у колесах, які треба міняти.', 'Без батарейок', 'Точка контролю на гальмівному вузлі колеса'),
    shot('cab', 'Екран 3.5″ у кабіні', 'Водій і диспетчер бачать точну позицію колеса.', 'Екран 3.5″', 'Екран WheelGuard із температурою кожного колеса'),
    shot('trailer', 'Змінні причепи', 'Система сама підхоплює оснащений напівпричіп після зчеплення.', 'Без кабелів', 'Бездротовий зв’язок між тягачем і напівпричепом'),
  ],
  en: [
    shot('rig', 'Full rig overview', 'Monitored points on tractor and semi-trailer wheels.', 'Axle 3 · 39 °C · normal', 'See-through tractor and semi-trailer with monitored points'),
    shot('module', '24V unit on the frame', 'Runs on vehicle power, with zero tire-service interference.', 'Power · 24 V', 'WheelGuard onboard unit mounted on the frame'),
    shot('wheel', 'Monitoring at the wheel', 'No batteries inside the wheels to replace.', 'No batteries', 'Monitored point on the wheel brake assembly'),
    shot('cab', '3.5″ cab display', 'Driver and dispatcher see the exact wheel position.', '3.5″ display', 'WheelGuard display showing the temperature of each wheel'),
    shot('trailer', 'Trailer swaps', 'Recognizes another equipped semi-trailer after coupling.', 'Cable-free', 'Wireless link between tractor and semi-trailer'),
  ],
};
