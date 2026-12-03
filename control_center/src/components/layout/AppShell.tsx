import type { ReactNode } from 'react';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';
import type { AppStore } from '../../hooks/useAppStore';
import type { PageId } from '../../types/mooie';
import { SaveBar } from '../ui/SaveBar';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

interface AppShellProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  store: AppStore;
  fullBleed?: boolean;
  children: ReactNode;
}

export function AppShell({
  activePage,
  onSelectPage,
  store,
  fullBleed = false,
  children,
}: AppShellProps) {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-canvas text-ink">
      <Sidebar
        activePage={activePage}
        onSelectPage={onSelectPage}
        services={store.services}
        errorCountTotal={store.errorCountTotal}
        errorCountByService={store.errorCountByService}
        isAdmin={store.systemFlags.is_admin}
        devWatcherEnabled={store.systemFlags.dev_watcher.enabled}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          activePage={activePage}
          runningCount={store.runningCount}
          totalCount={store.services.length}
          isAdmin={store.systemFlags.is_admin}
          batchBusy={store.batchBusy}
          onStartAll={store.handleStartAll}
          onStopAll={store.handleStopAll}
        />

        <main
          className={`relative flex-1 ${
            fullBleed ? 'flex min-h-0 flex-col overflow-hidden' : 'overflow-y-auto'
          }`}
        >
          {fullBleed ? (
            children
          ) : (
            <div className="mx-auto w-full max-w-5xl px-6 py-6">{children}</div>
          )}
        </main>

        <SaveBar
          dirtyCount={store.dirtyCount}
          saving={store.savingConfig}
          lastResult={store.lastSaveResult}
          busyServices={store.busyServices}
          onSave={store.commitDraft}
          onDiscard={store.discardDraft}
          onDismissResult={store.clearSaveResult}
          onRestartService={store.handleRestartService}
        />
      </div>

      {/* Crisp toast notices */}
      {store.toasts.length > 0 ? (
        <div
          aria-live="polite"
          className="pointer-events-none fixed right-5 bottom-16 z-40 flex w-80 flex-col gap-2"
        >
          {store.toasts.map((toast) => {
            const borderTone =
              toast.tone === 'error'
                ? 'border-status-danger/45'
                : toast.tone === 'warn'
                  ? 'border-status-warn/45'
                  : toast.tone === 'success'
                    ? 'border-status-running/45'
                    : 'border-strong';
            return (
              <div
                key={toast.id}
                className={`pointer-events-auto flex items-start gap-2.5 rounded-lg border ${borderTone} bg-surface px-3.5 py-2.5 text-xs text-ink`}
              >
                <span className="mt-0.5 shrink-0">
                  {toast.tone === 'error' || toast.tone === 'warn' ? (
                    <AlertCircle
                      size={15}
                      strokeWidth={1.5}
                      className={
                        toast.tone === 'error' ? 'text-status-danger' : 'text-status-warn'
                      }
                    />
                  ) : toast.tone === 'success' ? (
                    <CheckCircle2
                      size={15}
                      strokeWidth={1.5}
                      className="text-status-running"
                    />
                  ) : (
                    <Info size={15} strokeWidth={1.5} className="text-muted" />
                  )}
                </span>
                <p className="min-w-0 flex-1 leading-relaxed">{toast.message}</p>
                <button
                  type="button"
                  aria-label="Tutup notifikasi"
                  onClick={() => store.dismissToast(toast.id)}
                  className="shrink-0 rounded p-0.5 text-muted hover:bg-subtle hover:text-ink"
                >
                  <X size={13} strokeWidth={1.5} />
                </button>
              </div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
