import { CheckCircle2, Loader2, RotateCw, Save, Undo2, AlertTriangle, X } from 'lucide-react';
import { SERVICE_LABELS } from '../../lib/envMeta';
import type { SaveConfigResult, ServiceId } from '../../types/mooie';

interface SaveBarProps {
  dirtyCount: number;
  saving: boolean;
  lastResult: SaveConfigResult | null;
  busyServices: Record<string, boolean>;
  onSave: () => Promise<SaveConfigResult | null>;
  onDiscard: () => void;
  onDismissResult: () => void;
  onRestartService: (id: ServiceId) => Promise<void>;
}

function isKnownService(value: string): value is ServiceId {
  return (
    value === 'server' ||
    value === 'desktop_pet' ||
    value === 'game_watcher' ||
    value === 'discord_bot'
  );
}

export function SaveBar({
  dirtyCount,
  saving,
  lastResult,
  busyServices,
  onSave,
  onDiscard,
  onDismissResult,
  onRestartService,
}: SaveBarProps) {
  if (dirtyCount === 0 && !lastResult) {
    return null;
  }

  return (
    <div className="sticky bottom-0 z-20 border-t border-strong bg-surface px-6 py-3">
      {dirtyCount > 0 ? (
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-sm">
            <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-md bg-accent-primary/12 px-1.5 font-mono text-xs font-semibold tabular-nums text-accent-primary">
              {dirtyCount}
            </span>
            <span className="font-medium text-ink">
              perubahan konfigurasi belum disimpan ke <code className="font-mono text-xs">.env</code>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={onDiscard}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-sidebar disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Undo2 size={15} strokeWidth={1.5} />
              <span>Batalkan</span>
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void onSave()}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60"
            >
              {saving ? (
                <Loader2 size={15} strokeWidth={1.5} className="animate-spin" />
              ) : (
                <Save size={15} strokeWidth={1.5} />
              )}
              <span>{saving ? 'Menyimpan...' : 'Simpan Perubahan'}</span>
            </button>
          </div>
        </div>
      ) : lastResult ? (
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-status-running">
              <CheckCircle2 size={15} strokeWidth={1.5} />
              <span>
                Tersimpan (<span className="tabular-nums">{lastResult.written.length}</span> kunci)
              </span>
            </span>

            {lastResult.hot_reloaded.length > 0 ? (
              <span className="text-muted">
                Hot-reload:{' '}
                <span className="font-medium text-ink">
                  {lastResult.hot_reloaded
                    .map((s) => (isKnownService(s) ? SERVICE_LABELS[s] : s))
                    .join(', ')}
                </span>
              </span>
            ) : null}

            {lastResult.restart_required.length > 0 ? (
              <span className="inline-flex items-center gap-1 font-medium text-status-warn">
                <AlertTriangle size={14} strokeWidth={1.5} />
                <span>Perlu restart:</span>
              </span>
            ) : null}

            {lastResult.restart_required.map((svc) =>
              isKnownService(svc) ? (
                <button
                  key={svc}
                  type="button"
                  disabled={Boolean(busyServices[svc])}
                  onClick={() => void onRestartService(svc)}
                  className="inline-flex items-center gap-1 rounded-md border border-status-warn/40 bg-subtle px-2.5 py-1 text-xs font-medium text-ink transition-colors duration-150 hover:border-status-warn disabled:opacity-50"
                >
                  {busyServices[svc] ? (
                    <Loader2 size={13} strokeWidth={1.5} className="animate-spin" />
                  ) : (
                    <RotateCw size={13} strokeWidth={1.5} />
                  )}
                  <span>Restart {SERVICE_LABELS[svc]}</span>
                </button>
              ) : (
                <span key={svc} className="rounded bg-subtle px-2 py-0.5 font-mono text-[11px] text-ink">
                  {svc}
                </span>
              ),
            )}
          </div>

          <button
            type="button"
            onClick={onDismissResult}
            aria-label="Tutup ringkasan simpan"
            className="rounded-md p-1 text-muted transition-colors duration-150 hover:bg-subtle hover:text-ink"
          >
            <X size={15} strokeWidth={1.5} />
          </button>
        </div>
      ) : null}
    </div>
  );
}
