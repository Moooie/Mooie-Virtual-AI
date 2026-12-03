import { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  LayoutGrid,
  Mic,
  Radio,
  Shield,
  ShieldCheck,
  SlidersHorizontal,
  Terminal,
} from 'lucide-react';
import { NAV_GROUPS } from '../../lib/envMeta';
import { isTauriRuntime } from '../../lib/tauriApi';
import type { LogServiceId, PageId, ServiceId, ServiceSnapshot } from '../../types/mooie';
import { StatusLed } from '../ui/StatusLed';

interface SidebarProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  services: ServiceSnapshot[];
  errorCountTotal: number;
  errorCountByService: Record<LogServiceId, number>;
  isAdmin: boolean;
  devWatcherEnabled: boolean;
}

function GroupIcon({ groupId }: { groupId: string }) {
  switch (groupId) {
    case 'studio':
      return <LayoutGrid size={15} strokeWidth={1.5} />;
    case 'console':
      return <Terminal size={15} strokeWidth={1.5} />;
    case 'stream':
      return <Radio size={15} strokeWidth={1.5} />;
    case 'voice':
      return <Mic size={15} strokeWidth={1.5} />;
    default:
      return <SlidersHorizontal size={15} strokeWidth={1.5} />;
  }
}

export function Sidebar({
  activePage,
  onSelectPage,
  services,
  errorCountTotal,
  errorCountByService,
  isAdmin,
  devWatcherEnabled,
}: SidebarProps) {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const tauriMode = isTauriRuntime();

  function toggleGroup(groupId: string) {
    setCollapsed((prev) => ({ ...prev, [groupId]: !prev[groupId] }));
  }

  function getServiceStatus(id: ServiceId) {
    return services.find((s) => s.id === id)?.status ?? 'stopped';
  }

  const runningCount = services.filter((s) => s.status === 'running').length;

  return (
    <aside
      aria-label="Navigasi Utama"
      className="flex h-full w-[244px] shrink-0 flex-col border-r border-hairline bg-sidebar"
    >
      {/* Brand header */}
      <div className="flex h-[52px] shrink-0 items-center justify-between border-b border-hairline px-4">
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            aria-hidden="true"
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-accent-primary/30 bg-accent-primary text-xs font-bold tracking-tight text-surface"
          >
            M
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold leading-tight tracking-tight text-ink">
              Mooie Control
            </div>
            <div className="truncate text-[11px] leading-tight text-muted">
              Studio Supervisor
            </div>
          </div>
        </div>
        {!tauriMode ? (
          <span className="rounded border border-strong bg-subtle px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted">
            WEB
          </span>
        ) : null}
      </div>

      {/* Collapsible 5-group nav */}
      <nav className="flex-1 overflow-y-auto px-2.5 py-3">
        <div className="space-y-2.5">
          {NAV_GROUPS.map((group) => {
            const isCollapsed = Boolean(collapsed[group.id]);
            const showGroupErrorBadge = group.id === 'console' && errorCountTotal > 0;

            return (
              <div key={group.id}>
                <button
                  type="button"
                  onClick={() => toggleGroup(group.id)}
                  aria-expanded={!isCollapsed}
                  className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-[11px] font-semibold uppercase tracking-wider text-muted transition-colors duration-150 hover:bg-subtle hover:text-ink"
                >
                  <span className="flex items-center gap-2">
                    <GroupIcon groupId={group.id} />
                    <span>{group.label}</span>
                  </span>
                  <span className="flex items-center gap-1.5">
                    {showGroupErrorBadge ? (
                      <span className="rounded-md bg-status-danger px-1.5 py-0.5 font-mono text-[10px] font-semibold leading-none tabular-nums text-surface">
                        {errorCountTotal > 99 ? '99+' : errorCountTotal}
                      </span>
                    ) : null}
                    {isCollapsed ? (
                      <ChevronRight size={14} strokeWidth={1.5} />
                    ) : (
                      <ChevronDown size={14} strokeWidth={1.5} />
                    )}
                  </span>
                </button>

                {!isCollapsed ? (
                  <ul className="mt-1 space-y-0.5">
                    {group.items.map((item) => {
                      const isActive = activePage === item.id;
                      const itemErrorCount =
                        item.id === 'console-all'
                          ? errorCountTotal
                          : item.serviceFilter
                            ? errorCountByService[item.serviceFilter] ?? 0
                            : 0;
                      const svcStatus =
                        item.serviceFilter && item.serviceFilter !== 'build'
                          ? getServiceStatus(item.serviceFilter)
                          : null;

                      return (
                        <li key={item.id}>
                          <button
                            type="button"
                            onClick={() => onSelectPage(item.id)}
                            aria-current={isActive ? 'page' : undefined}
                            className={`relative flex w-full items-center justify-between rounded-md px-2.5 py-1.5 pl-3.5 text-left text-[13px] transition-colors duration-150 ${
                              isActive
                                ? 'bg-surface font-semibold text-ink border border-hairline'
                                : 'border border-transparent font-normal text-muted hover:bg-subtle hover:text-ink'
                            }`}
                          >
                            {isActive ? (
                              <span
                                aria-hidden="true"
                                className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-accent-primary"
                              />
                            ) : null}
                            <span className="flex min-w-0 items-center gap-2">
                              {svcStatus ? <StatusLed status={svcStatus} /> : null}
                              <span className="truncate">{item.label}</span>
                            </span>
                            {itemErrorCount > 0 ? (
                              <span className="ml-2 shrink-0 rounded bg-status-danger/12 px-1.5 py-0.5 font-mono text-[10px] font-semibold leading-none tabular-nums text-status-danger">
                                {itemErrorCount > 99 ? '99+' : itemErrorCount}
                              </span>
                            ) : null}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </div>
            );
          })}
        </div>
      </nav>

      {/* Bottom studio status strip */}
      <div className="shrink-0 border-t border-hairline px-3.5 py-2.5 text-xs">
        <div className="flex items-center justify-between">
          <StatusLed
            tone={runningCount === 4 ? 'running' : runningCount > 0 ? 'warn' : 'idle'}
            label={`${runningCount}/4 Layanan Aktif`}
          />
          <span
            className={`inline-flex items-center gap-1 font-medium ${
              isAdmin ? 'text-status-running' : 'text-muted'
            }`}
          >
            {isAdmin ? (
              <ShieldCheck size={14} strokeWidth={1.5} />
            ) : (
              <Shield size={14} strokeWidth={1.5} />
            )}
            <span>{isAdmin ? 'Admin' : 'Standar'}</span>
          </span>
        </div>
        {devWatcherEnabled ? (
          <div className="mt-1.5 flex items-center gap-1.5 rounded bg-subtle px-2 py-1 text-[11px] font-medium text-status-warn">
            <StatusLed tone="warn" pulse />
            <span>Auto-Reload .py Aktif</span>
          </div>
        ) : null}
      </div>
    </aside>
  );
}
