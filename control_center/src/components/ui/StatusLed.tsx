import type { ServiceStatus } from '../../types/mooie';

export type LedTone = 'running' | 'warn' | 'danger' | 'idle';

interface StatusLedProps {
  tone?: LedTone;
  status?: ServiceStatus;
  label?: string;
  pulse?: boolean;
  className?: string;
}

const TONE_COLOR: Record<LedTone, string> = {
  running: 'bg-status-running',
  warn: 'bg-status-warn',
  danger: 'bg-status-danger',
  idle: 'bg-strong',
};

export function serviceStatusToTone(status: ServiceStatus): LedTone {
  switch (status) {
    case 'running':
      return 'running';
    case 'starting':
    case 'restarting':
      return 'warn';
    case 'crashed':
      return 'danger';
    default:
      return 'idle';
  }
}

export function serviceStatusLabel(status: ServiceStatus): string {
  switch (status) {
    case 'running':
      return 'Berjalan';
    case 'starting':
      return 'Memulai';
    case 'restarting':
      return 'Memuat Ulang';
    case 'crashed':
      return 'Terhenti (Error)';
    default:
      return 'Berhenti';
  }
}

export function StatusLed({ tone, status, label, pulse, className = '' }: StatusLedProps) {
  const resolvedTone = tone ?? (status ? serviceStatusToTone(status) : 'idle');
  const shouldPulse = pulse ?? (status === 'starting' || status === 'restarting');

  return (
    <span className={`inline-flex items-center gap-1.5 ${className}`}>
      <span
        aria-hidden="true"
        className={`inline-block h-2 w-2 shrink-0 rounded-full ${TONE_COLOR[resolvedTone]} ${
          shouldPulse ? 'animate-pulse' : ''
        }`}
      />
      {label ? <span className="text-xs font-medium text-muted">{label}</span> : null}
    </span>
  );
}
