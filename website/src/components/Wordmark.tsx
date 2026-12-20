/*
 * The WheelGuard wordmark: "wheelguard" in lowercase, where the two "e" letters
 * are drawn as a pair of wheels on one axle. The second wheel is the hot one.
 */
function WheelE({ className = '' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 100 100"
      aria-hidden="true"
      className={`mx-[0.015em] inline-block h-[0.54em] w-[0.54em] align-[-0.015em] ${className}`}
    >
      <circle cx="50" cy="50" r="40" fill="none" stroke="currentColor" strokeWidth="20" />
      <rect x="10" y="40" width="80" height="20" fill="currentColor" />
    </svg>
  );
}

export function Wordmark({ className = '', hotClassName = 'text-accent' }: { className?: string; hotClassName?: string }) {
  return (
    <span
      role="img"
      aria-label="WheelGuard"
      className={`inline-block whitespace-nowrap font-extrabold leading-none tracking-[0.005em] ${className}`}
    >
      <span aria-hidden="true">wh</span>
      <WheelE />
      <WheelE className={hotClassName} />
      <span aria-hidden="true">lguard</span>
    </span>
  );
}
