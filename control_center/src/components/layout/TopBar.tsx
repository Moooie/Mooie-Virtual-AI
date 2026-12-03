import { ChevronRight, Loader2, Play, Shield, ShieldCheck, Square } from 'lucide-react';
import { findBreadcrumb } from '../../lib/envMeta';
import type { PageId } from '../../types/mooie';
import { StatusLed } from '../ui/StatusLed';

interface TopBarProps {
  activePage: PageId;
  runningCount: number;
  totalCount: number;
  isAdmin: boolean;
  batchBusy: 'start' | 'stop' | null;
  onStartAll: () => Promise<void>;
  onStopAll: () => Promise<void>;
}

export function TopBar({
  activePage,
  runningCount,
  totalCount,
  isAdmin,
  batchBusy,
  onStartAll,
  onStopAll,
}: TopBarProps) {
  const crumb = findBreadcrumb(activePage);
  const runningTone =
    runningCount === totalCount
      ? 'running'
      : runningCount > 0
        ? 'warn'
        : 'idle';

  return (
    <header className="flex h-[52px] shrink-0 items-center justify-between gap-4 border-b border-hairline bg-sidebar px-6">
      {/* Breadcrumb */}
      <div className="flex min-w-0 items-center gap-1.5 text-sm">
        <span className="truncate text-muted">{crumb.group}</span>
        <ChevronRight size={15} strokeWidth={1.5} className="shrink-0 text-strong" />
        <h1 className="truncate font-semibold tracking-tight text-ink">{crumb.page}</h1>
      </div>

      {/* Right actions */}
      <div className="flex shrink-0 items-center gap-2.5">
        <div className="hidden items-center gap-2 rounded-md border border-hairline bg-surface px-2.5 py-1 sm:inline-flex">
          <StatusLed tone={runningTone} />
          <span className="font-mono text-xs font-medium tabular-nums text-ink">
            {runningCount}/{totalCount} Running
          </span>
        </div>

        <button
          type="button"
          disabled={batchBusy !== null}
          onClick={() => void onStartAll()}
          className="inline-flex h-8 items-center gap-1.5 rounded-md bg-accent-primary px-3 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60"
        >
          {batchBusy === 'start' ? (
            <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
          ) : (
            <Play size={14} strokeWidth={1.5} />
          )}
          <span>Start All</span>
        </button>

        <button
          type="button"
          disabled={batchBusy !== null || runningCount === 0}
          onClick={() => void onStopAll()}
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 text-xs font-semibold text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-50"
        >
          {batchBusy === 'stop' ? (
            <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
          ) : (
            <Square size={14} strokeWidth={1.5} />
          )}
          <span>Stop All</span>
        </button>

        <span
          title={
            isAdmin
              ? 'Berjalan dengan hak Administrator Windows'
              : 'Berjalan dalam mode Pengguna Standar'
          }
          className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium ${
            isAdmin
              ? 'border-status-running/35 bg-surface text-status-running'
              : 'border-hairline bg-subtle text-muted'
          }`}
        >
          {isAdmin ? (
            <ShieldCheck size={14} strokeWidth={1.5} />
          ) : (
            <Shield size={14} strokeWidth={1.5} />
          )}
          <span>{isAdmin ? 'Admin' : 'Standard'}</span>
        </span>
      </div>
    </header>
  );
}
