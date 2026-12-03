import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDownToLine,
  Copy,
  Lock,
  Search,
  Trash2,
  Unlock,
} from 'lucide-react';
import type { AppStore } from '../../hooks/useAppStore';
import { LOG_SERVICE_LABELS, formatLogTime } from '../../lib/envMeta';
import type { LogLevel, LogServiceId, PageId } from '../../types/mooie';

interface LiveConsolePageProps {
  store: AppStore;
  initialFilter: LogServiceId | null;
  onNavigate: (page: PageId) => void;
}

const SERVICE_TABS: Array<{ id: LogServiceId | null; label: string; page?: PageId }> = [
  { id: null, label: 'All Logs', page: 'console-all' },
  { id: 'server', label: 'Server (:8000)', page: 'console-server' },
  { id: 'desktop_pet', label: 'Desktop Pet', page: 'console-desktop-pet' },
  { id: 'game_watcher', label: 'Game Watcher (:8001)', page: 'console-game-watcher' },
  { id: 'discord_bot', label: 'Discord Bot', page: 'console-discord-bot' },
  { id: 'build', label: 'Build Pet' },
];

type SeverityFilter = 'all' | 'warn' | 'error';

export function LiveConsolePage({
  store,
  initialFilter,
  onNavigate,
}: LiveConsolePageProps) {
  const [selectedService, setSelectedService] = useState<LogServiceId | null>(initialFilter);
  const [severity, setSeverity] = useState<SeverityFilter>('all');
  const [search, setSearch] = useState('');
  const [autoScroll, setAutoScroll] = useState(true);
  const viewportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setSelectedService(initialFilter);
  }, [initialFilter]);

  const filteredLogs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return store.logs.filter((entry) => {
      if (selectedService && entry.service !== selectedService) return false;
      if (severity === 'error' && entry.level !== 'error') return false;
      if (severity === 'warn' && entry.level === 'info') return false;
      if (q && !entry.line.toLowerCase().includes(q) && !entry.service.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [store.logs, selectedService, severity, search]);

  useEffect(() => {
    if (!autoScroll || !viewportRef.current) return;
    viewportRef.current.scrollTop = viewportRef.current.scrollHeight;
  }, [filteredLogs.length, autoScroll]);

  function handleSelectTab(tab: (typeof SERVICE_TABS)[number]) {
    setSelectedService(tab.id);
    if (tab.page) {
      onNavigate(tab.page);
    }
  }

  async function handleCopy() {
    if (filteredLogs.length === 0) {
      store.notify('Tidak ada baris log untuk disalin.', 'info');
      return;
    }
    const text = filteredLogs
      .map(
        (row) =>
          `[${formatLogTime(row.ts_ms)}] [${row.service}] [${row.level.toUpperCase()}] ${row.line}`,
      )
      .join('\n');
    try {
      await navigator.clipboard.writeText(text);
      store.notify(`${filteredLogs.length} baris log disalin ke clipboard.`, 'success');
    } catch {
      store.notify('Gagal menyalin log ke clipboard.', 'error');
    }
  }

  function levelBadgeClass(level: LogLevel): string {
    if (level === 'error') return 'text-[#F27474] font-semibold';
    if (level === 'warn') return 'text-[#E5A93C] font-medium';
    return 'text-[#A39D91]';
  }

  function lineColorClass(level: LogLevel): string {
    if (level === 'error') return 'text-[#F8B4B4]';
    if (level === 'warn') return 'text-[#F3D28B]';
    return 'text-console-text';
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-canvas">
      {/* Filter & Service Tab Bar */}
      <div className="shrink-0 space-y-2.5 border-b border-hairline bg-surface px-6 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* Service Tabs */}
          <div className="flex flex-wrap items-center gap-1">
            {SERVICE_TABS.map((tab) => {
              const active = selectedService === tab.id;
              const errCount =
                tab.id === null
                  ? store.errorCountTotal
                  : store.errorCountByService[tab.id] ?? 0;
              return (
                <button
                  key={tab.label}
                  type="button"
                  onClick={() => handleSelectTab(tab)}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors duration-150 ${
                    active
                      ? 'border-accent-primary bg-accent-primary text-surface'
                      : 'border-hairline bg-subtle text-ink hover:border-strong'
                  }`}
                >
                  <span>{tab.label}</span>
                  {errCount > 0 ? (
                    <span
                      className={`rounded px-1 py-0.5 font-mono text-[10px] leading-none tabular-nums ${
                        active
                          ? 'bg-surface/20 text-surface'
                          : 'bg-status-danger/15 text-status-danger'
                      }`}
                    >
                      {errCount > 99 ? '99+' : errCount}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>

          <div className="font-mono text-xs tabular-nums text-muted">
            {filteredLogs.length} / {store.logs.length} baris
          </div>
        </div>

        {/* Search + Severity + Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-1 flex-wrap items-center gap-2">
            <div className="relative min-w-[220px] flex-1 max-w-md">
              <Search
                size={14}
                strokeWidth={1.5}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Cari kata kunci log..."
                className="w-full rounded-md border border-hairline bg-surface py-1.5 pr-3 pl-8 text-xs text-ink placeholder:text-muted/65 hover:border-strong focus:border-accent-primary focus:outline-none"
              />
            </div>

            <div className="inline-flex rounded-md border border-hairline bg-subtle p-0.5">
              {(
                [
                  { id: 'all', label: 'Semua' },
                  { id: 'warn', label: 'Warn+' },
                  { id: 'error', label: 'Error' },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setSeverity(opt.id)}
                  className={`rounded px-2.5 py-1 text-xs font-medium transition-colors duration-150 ${
                    severity === opt.id
                      ? 'bg-surface text-ink border border-hairline'
                      : 'text-muted hover:text-ink border border-transparent'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setAutoScroll((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 ${
                autoScroll
                  ? 'border-status-running/35 bg-surface text-status-running'
                  : 'border-hairline bg-subtle text-muted hover:text-ink'
              }`}
            >
              {autoScroll ? (
                <Unlock size={13} strokeWidth={1.5} />
              ) : (
                <Lock size={13} strokeWidth={1.5} />
              )}
              <span>{autoScroll ? 'Auto-Scroll' : 'Gulir Terkunci'}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                if (viewportRef.current) {
                  viewportRef.current.scrollTop = viewportRef.current.scrollHeight;
                }
              }}
              title="Lompat ke baris terbaru"
              className="inline-flex items-center gap-1 rounded-md border border-hairline bg-surface px-2 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle"
            >
              <ArrowDownToLine size={13} strokeWidth={1.5} />
            </button>

            <button
              type="button"
              onClick={() => void handleCopy()}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-2.5 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle"
            >
              <Copy size={13} strokeWidth={1.5} />
              <span>Copy</span>
            </button>

            <button
              type="button"
              onClick={() => void store.handleClearLogs(selectedService)}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-2.5 py-1.5 text-xs font-medium text-status-danger transition-colors duration-150 hover:border-status-danger/45 hover:bg-status-danger/6"
            >
              <Trash2 size={13} strokeWidth={1.5} />
              <span>Clear</span>
            </button>
          </div>
        </div>
      </div>

      {/* Warm Charcoal Terminal Surface */}
      <div
        ref={viewportRef}
        className="console-scroll flex-1 overflow-y-auto bg-console-bg px-5 py-3.5 font-mono text-[12px] leading-relaxed text-console-text"
      >
        {filteredLogs.length === 0 ? (
          <div className="flex h-full items-center justify-center text-xs text-console-muted">
            Belum ada log untuk filter{' '}
            {selectedService ? LOG_SERVICE_LABELS[selectedService] : 'All Logs'}.
          </div>
        ) : (
          <div className="space-y-0.5">
            {filteredLogs.map((row, idx) => (
              <div
                key={`${row.ts_ms}-${row.service}-${idx}`}
                className="flex items-start gap-2.5 rounded px-1.5 py-0.5 hover:bg-white/[0.04]"
              >
                <span className="shrink-0 select-none tabular-nums text-console-muted">
                  {formatLogTime(row.ts_ms)}
                </span>
                <span className="w-[104px] shrink-0 truncate text-[#C9C1B3]">
                  [{row.service}]
                </span>
                <span className={`w-11 shrink-0 uppercase ${levelBadgeClass(row.level)}`}>
                  {row.level}
                </span>
                <span className={`min-w-0 flex-1 whitespace-pre-wrap break-words ${lineColorClass(row.level)}`}>
                  {row.line}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
