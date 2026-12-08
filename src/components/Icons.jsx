import React from 'react';

const baseProps = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.75,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
};

export function WheelLogoIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3v6M12 15v6M3 12h6M15 12h6" />
    </svg>
  );
}

export function GaugeIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M3.5 18a9 9 0 1 1 17 0" />
      <path d="M12 14l4-4" />
      <circle cx="12" cy="14" r="1.2" />
    </svg>
  );
}

export function ListIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M9 6h11M9 12h11M9 18h11" />
      <circle cx="4.5" cy="6" r="1" />
      <circle cx="4.5" cy="12" r="1" />
      <circle cx="4.5" cy="18" r="1" />
    </svg>
  );
}

export function FlaskIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M9 3h6M10 3v6.2L4.9 18a2 2 0 0 0 1.7 3h10.8a2 2 0 0 0 1.7-3L14 9.2V3" />
      <path d="M7.5 15h9" />
    </svg>
  );
}

export function SlidersIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1" />
      <circle cx="15" cy="6" r="2" />
      <circle cx="9" cy="12" r="2" />
      <circle cx="17" cy="18" r="2" />
    </svg>
  );
}

export function PlugIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0V7zM12 17v5" />
    </svg>
  );
}

export function UnplugIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0V7zM12 17v5M3 3l18 18" />
    </svg>
  );
}

export function ThemeIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" />
    </svg>
  );
}

export function AlertIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
      <path d="M12 9v4M12 17h.01" />
    </svg>
  );
}

export function CheckCircleIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12.5 2.8 2.8L16 10" />
    </svg>
  );
}

export function CanIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M2 12h20" />
      <path d="M6 12V7M12 12V5M18 12V7M6 12v5M18 12v5" />
      <circle cx="6" cy="7" r="1.5" />
      <circle cx="12" cy="5" r="1.5" />
      <circle cx="18" cy="7" r="1.5" />
    </svg>
  );
}

export function BleIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="m7 7 10 10-5 5V2l5 5L7 17" />
    </svg>
  );
}

export function LteIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M5 20v-4M10 20v-8M15 20v-12M20 20V4" />
    </svg>
  );
}

export function SdIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M7 3h8l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" />
      <path d="M10 7v3M13 7v3M16 8v2" />
    </svg>
  );
}

export function DownloadIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />
    </svg>
  );
}

export function ActivityIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
    </svg>
  );
}

export function FlagIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M5 15s1-1 4-1 5 2 8 2 3-1 3-1V4s-1 1-3 1-5-2-8-2-4 1-4 1z" />
      <path d="M5 22V4" />
    </svg>
  );
}

export function PlayIcon({ className = 'icon icon-play' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <polygon points="6 4 20 12 6 20 6 4" />
    </svg>
  );
}

export function StopIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <rect x="6" y="6" width="12" height="12" rx="1.5" />
    </svg>
  );
}

export function PauseIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <rect x="6" y="4" width="4" height="16" />
      <rect x="14" y="4" width="4" height="16" />
    </svg>
  );
}

export function RotateCcwIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
      <path d="M3 3v5h5" />
    </svg>
  );
}

export function UndoIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M9 14 4 9l5-5" />
      <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
    </svg>
  );
}

export function CopyIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <rect x="9" y="9" width="13" height="13" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  );
}

export function CheckIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M20 6 9 17l-5-5" />
    </svg>
  );
}

export function EditIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M12 20h9" />
      <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
    </svg>
  );
}

export function TrashIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M3 6h18" />
      <path d="M8 6V4h8v2" />
      <path d="M19 6l-1 14H6L5 6" />
    </svg>
  );
}

export function VolumeOnIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M11 5 6 9H2v6h4l5 4V5Z" />
      <path d="M15.5 8.5a5 5 0 0 1 0 7" />
      <path d="M19 5a10 10 0 0 1 0 14" />
    </svg>
  );
}

export function VolumeOffIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M11 5 6 9H2v6h4l5 4V5Z" />
      <path d="m22 9-6 6M16 9l6 6" />
    </svg>
  );
}

export function CpuIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <path d="M9 9h6v6H9Z" />
      <path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2" />
    </svg>
  );
}

export function WifiIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <path d="M5 12.6a11 11 0 0 1 14 0" />
      <path d="M1.5 9a16 16 0 0 1 21 0" />
      <path d="M8.5 16.1a6 6 0 0 1 7 0" />
      <circle cx="12" cy="20" r="1" />
    </svg>
  );
}

export function GlobeIcon({ className = 'icon' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" {...baseProps}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3a14 14 0 0 1 3.6 9 14 14 0 0 1-3.6 9 14 14 0 0 1-3.6-9A14 14 0 0 1 12 3Z" />
    </svg>
  );
}

export function IconSwap({ active, inactiveIcon, activeIcon }) {
  return (
    <span className="icon-swap" data-active={active ? 'true' : 'false'} aria-hidden="true">
      <span className="icon-layer icon-inactive">{inactiveIcon}</span>
      <span className="icon-layer icon-active">{activeIcon}</span>
    </span>
  );
}
