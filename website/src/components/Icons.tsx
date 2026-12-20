import type { SVGProps } from 'react';

interface IconProps extends SVGProps<SVGSVGElement> {
  size?: number;
  weight?: 'regular' | 'semibold';
}

function strokeFor(weight: 'regular' | 'semibold') {
  return weight === 'semibold' ? 2 : 1.5;
}

export function BrandMark({ className = 'h-7 w-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#11161C" />
      <circle cx="16" cy="16" r="10" stroke="#F1F5F9" strokeWidth="2.2" />
      <circle cx="16" cy="16" r="5.2" stroke="#EA580C" strokeWidth="2" />
      <circle cx="16" cy="16" r="2.2" fill="#EA580C" />
    </svg>
  );
}

export function ArrowRightIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="M4.5 10h11M11 5.5 15.5 10 11 14.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function PhoneIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path
        d="M5.2 3.5h2.4l1.1 3.2-1.5 1.1a9.4 9.4 0 0 0 5 5l1.1-1.5 3.2 1.1v2.4a1.5 1.5 0 0 1-1.6 1.5A12.4 12.4 0 0 1 3.7 5.1 1.5 1.5 0 0 1 5.2 3.5Z"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function TelegramIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="M17.2 3.4 2.8 9.2l4.8 1.9 1.9 4.8 2.4-2.8 3.6 2.7 1.7-12.4Z" vectorEffect="non-scaling-stroke" />
      <path d="M7.6 11.1 14.4 6.2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function ViberIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path
        d="M4.2 14.2V6.2A2.7 2.7 0 0 1 6.9 3.5h6.2a2.7 2.7 0 0 1 2.7 2.7v5.3a2.7 2.7 0 0 1-2.7 2.7H7.4l-3.2 2.3v-2.3Z"
        vectorEffect="non-scaling-stroke"
      />
      <path d="M7.7 7.1c.5 1.8 2 3.2 3.8 3.7" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function MailIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <rect x="2.8" y="4.5" width="14.4" height="11" rx="2" vectorEffect="non-scaling-stroke" />
      <path d="m3.6 5.6 6.4 5 6.4-5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function MenuIcon({ size = 20, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="M3.5 5.5h13M3.5 10h13M3.5 14.5h13" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function CloseIcon({ size = 20, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="m5 5 10 10M15 5 5 15" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function PlayIcon({ size = 16, className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="currentColor"
      aria-hidden="true"
      className={`translate-x-[1.5px] ${className}`}
      {...props}
    >
      <path d="M4.2 3.1a.9.9 0 0 1 1.36-.77l7.5 4.9a.9.9 0 0 1 0 1.54l-7.5 4.9a.9.9 0 0 1-1.36-.77V3.1Z" />
    </svg>
  );
}

export function PauseIcon({ size = 16, className = '', ...props }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" className={className} {...props}>
      <rect x="3.5" y="2.8" width="3.2" height="10.4" rx="1" />
      <rect x="9.3" y="2.8" width="3.2" height="10.4" rx="1" />
    </svg>
  );
}

export function ChevronDownIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="m5.5 7.5 4.5 5 4.5-5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function ThermometerIcon({ size = 20, weight = 'regular', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="M12 11.4V4.5a2 2 0 1 0-4 0v6.9a3.5 3.5 0 1 0 4 0Z" vectorEffect="non-scaling-stroke" />
      <circle cx="10" cy="14" r="1.2" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function RadioIcon({ size = 20, weight = 'regular', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <circle cx="10" cy="10" r="1.6" fill="currentColor" stroke="none" />
      <path d="M6.8 6.8a4.5 4.5 0 0 0 0 6.4M13.2 6.8a4.5 4.5 0 0 1 0 6.4" vectorEffect="non-scaling-stroke" />
      <path d="M4.2 4.2a8.2 8.2 0 0 0 0 11.6M15.8 4.2a8.2 8.2 0 0 1 0 11.6" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function ShieldCheckIcon({ size = 20, weight = 'regular', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="M10 2.6 4 5.2v4.6c0 3.7 2.5 6.8 6 7.8 3.5-1 6-4.1 6-7.8V5.2l-6-2.6Z" vectorEffect="non-scaling-stroke" />
      <path d="m7.3 10.1 1.9 1.9 3.7-3.9" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function CpuFrameIcon({ size = 20, weight = 'regular', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <rect x="5" y="5" width="10" height="10" rx="2" vectorEffect="non-scaling-stroke" />
      <path d="M8 2.5V5M12 2.5V5M8 15v2.5M12 15v2.5M2.5 8H5M2.5 12H5M15 8h2.5M15 12h2.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function DisplayUnitIcon({ size = 20, weight = 'regular', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <rect x="2.8" y="4" width="14.4" height="10.2" rx="2" vectorEffect="non-scaling-stroke" />
      <path d="M7.2 16.8h5.6M10 14.2v2.6" vectorEffect="non-scaling-stroke" />
      <circle cx="14.2" cy="9.1" r="1.2" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function CheckIcon({ size = 16, weight = 'semibold', className = '', ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeFor(weight)}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      <path d="m4.5 10.4 3.6 3.6 7.4-7.8" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
