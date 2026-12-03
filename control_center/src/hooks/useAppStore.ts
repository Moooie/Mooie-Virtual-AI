import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ENV_DEFAULTS, SERVICE_LABELS } from '../lib/envMeta';
import {
  clearServiceLogs,
  getServiceLogs,
  getServicesSnapshot,
  getSystemFlags,
  listenServiceLog,
  listenServiceStatus,
  loadConfig,
  restartService,
  saveConfig,
  setAutoStartOnLaunch,
  setDevWatcherConfig,
  setPetRuntime,
  startAllServices,
  startService,
  stopAllServices,
  stopService,
} from '../lib/tauriApi';
import type {
  DevWatcherConfig,
  EnvEntry,
  LogEntry,
  LogServiceId,
  PetRuntime,
  SaveConfigResult,
  ServiceId,
  ServiceSnapshot,
  SystemFlags,
  ToastNotice,
} from '../types/mooie';

const MAX_LOG_ROWS = 5000;

const INITIAL_SERVICES: ServiceSnapshot[] = [
  { id: 'server', label: SERVICE_LABELS.server, status: 'stopped', pid: null, uptime_secs: 0, memory_mb: 0, port: 8000, last_exit_code: null },
  { id: 'desktop_pet', label: SERVICE_LABELS.desktop_pet, status: 'stopped', pid: null, uptime_secs: 0, memory_mb: 0, port: null, last_exit_code: null },
  { id: 'game_watcher', label: SERVICE_LABELS.game_watcher, status: 'stopped', pid: null, uptime_secs: 0, memory_mb: 0, port: 8001, last_exit_code: null },
  { id: 'discord_bot', label: SERVICE_LABELS.discord_bot, status: 'stopped', pid: null, uptime_secs: 0, memory_mb: 0, port: null, last_exit_code: null },
];

const INITIAL_FLAGS: SystemFlags = {
  is_admin: false,
  workspace_root: '.',
  dev_watcher: {
    enabled: false,
    server: false,
    game_watcher: false,
    discord_bot: false,
  },
  pet_runtime: 'tauri',
  auto_start_on_launch: true,
};

export interface AppStore {
  services: ServiceSnapshot[];
  busyServices: Record<string, boolean>;
  batchBusy: 'start' | 'stop' | null;
  runningCount: number;
  logs: LogEntry[];
  errorCountTotal: number;
  errorCountByService: Record<LogServiceId, number>;
  entriesMap: Record<string, EnvEntry>;
  draft: Record<string, string>;
  dirtyCount: number;
  savingConfig: boolean;
  lastSaveResult: SaveConfigResult | null;
  systemFlags: SystemFlags;
  toasts: ToastNotice[];
  notify: (message: string, tone?: ToastNotice['tone']) => void;
  dismissToast: (id: number) => void;
  getValue: (key: string) => string;
  getEntry: (key: string) => EnvEntry | undefined;
  setField: (key: string, value: string) => void;
  setFields: (updates: Record<string, string>) => void;
  discardDraft: () => void;
  commitDraft: () => Promise<SaveConfigResult | null>;
  clearSaveResult: () => void;
  refreshConfig: () => Promise<void>;
  handleStartService: (id: ServiceId) => Promise<void>;
  handleStopService: (id: ServiceId) => Promise<void>;
  handleRestartService: (id: ServiceId) => Promise<void>;
  handleStartAll: () => Promise<void>;
  handleStopAll: () => Promise<void>;
  handleClearLogs: (id: LogServiceId | null) => Promise<void>;
  handleUpdateDevWatcher: (cfg: DevWatcherConfig) => Promise<void>;
  handleUpdatePetRuntime: (rt: PetRuntime) => Promise<void>;
  handleUpdateAutoStartOnLaunch: (enabled: boolean) => Promise<void>;
}

export function useAppStore(): AppStore {
  const [services, setServices] = useState<ServiceSnapshot[]>(INITIAL_SERVICES);
  const [busyServices, setBusyServices] = useState<Record<string, boolean>>({});
  const [batchBusy, setBatchBusy] = useState<'start' | 'stop' | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [entriesMap, setEntriesMap] = useState<Record<string, EnvEntry>>({});
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [savingConfig, setSavingConfig] = useState(false);
  const [lastSaveResult, setLastSaveResult] = useState<SaveConfigResult | null>(null);
  const [systemFlags, setSystemFlags] = useState<SystemFlags>(INITIAL_FLAGS);
  const [toasts, setToasts] = useState<ToastNotice[]>([]);
  const toastIdRef = useRef(1);

  const notify = useCallback((message: string, tone: ToastNotice['tone'] = 'info') => {
    const id = toastIdRef.current++;
    setToasts((prev) => [...prev.slice(-3), { id, tone, message }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 4200);
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const refreshConfig = useCallback(async () => {
    try {
      const res = await loadConfig();
      const map: Record<string, EnvEntry> = {};
      for (const entry of res.entries) {
        map[entry.key] = entry;
      }
      setEntriesMap(map);
    } catch (err) {
      notify(`Gagal memuat konfigurasi: ${String(err)}`, 'error');
    }
  }, [notify]);

  // Initial load + Tauri event subscriptions
  useEffect(() => {
    let active = true;
    let unlistenStatus: (() => void) | null = null;
    let unlistenLog: (() => void) | null = null;

    async function bootstrap() {
      try {
        const [snaps, initialLogs, flags] = await Promise.all([
          getServicesSnapshot(),
          getServiceLogs(null, MAX_LOG_ROWS),
          getSystemFlags(),
        ]);
        if (!active) return;
        if (snaps.length > 0) setServices(snaps);
        setLogs(initialLogs.slice(-MAX_LOG_ROWS));
        setSystemFlags({
          ...flags,
          auto_start_on_launch: flags.auto_start_on_launch ?? true,
        });
      } catch (err) {
        if (active) notify(`Gagal inisialisasi status: ${String(err)}`, 'error');
      }

      await refreshConfig();

      try {
        unlistenStatus = await listenServiceStatus((next) => {
          if (active && next.length > 0) {
            setServices(next);
          }
        });
        unlistenLog = await listenServiceLog((entry) => {
          if (!active) return;
          setLogs((prev) => {
            if (prev.length >= MAX_LOG_ROWS) {
              return [...prev.slice(prev.length - MAX_LOG_ROWS + 1), entry];
            }
            return [...prev, entry];
          });
        });
      } catch (err) {
        if (active) notify(`Listener event tidak tersedia: ${String(err)}`, 'warn');
      }
    }

    void bootstrap();

    return () => {
      active = false;
      if (unlistenStatus) unlistenStatus();
      if (unlistenLog) unlistenLog();
    };
  }, [notify, refreshConfig]);

  const getEntry = useCallback(
    (key: string): EnvEntry | undefined => entriesMap[key],
    [entriesMap],
  );

  const getValue = useCallback(
    (key: string): string => {
      if (Object.prototype.hasOwnProperty.call(draft, key)) {
        return draft[key];
      }
      const entry = entriesMap[key];
      if (entry) {
        if (entry.secret) return '';
        return entry.value;
      }
      return ENV_DEFAULTS[key] ?? '';
    },
    [draft, entriesMap],
  );

  const setField = useCallback(
    (key: string, value: string) => {
      setLastSaveResult(null);
      setDraft((prev) => {
        const entry = entriesMap[key];
        const baseline = entry ? (entry.secret ? undefined : entry.value) : ENV_DEFAULTS[key] ?? '';
        const next = { ...prev };
        if (baseline !== undefined && value === baseline) {
          delete next[key];
        } else {
          next[key] = value;
        }
        return next;
      });
    },
    [entriesMap],
  );

  const setFields = useCallback(
    (updates: Record<string, string>) => {
      setLastSaveResult(null);
      setDraft((prev) => {
        const next = { ...prev };
        for (const [key, value] of Object.entries(updates)) {
          const entry = entriesMap[key];
          const baseline = entry ? (entry.secret ? undefined : entry.value) : ENV_DEFAULTS[key] ?? '';
          if (baseline !== undefined && value === baseline) {
            delete next[key];
          } else {
            next[key] = value;
          }
        }
        return next;
      });
    },
    [entriesMap],
  );

  const discardDraft = useCallback(() => {
    setDraft({});
  }, []);

  const clearSaveResult = useCallback(() => {
    setLastSaveResult(null);
  }, []);

  const commitDraft = useCallback(async (): Promise<SaveConfigResult | null> => {
    const keys = Object.keys(draft);
    if (keys.length === 0) return null;
    setSavingConfig(true);
    try {
      const res = await saveConfig(draft);
      setDraft({});
      setLastSaveResult(res);
      await refreshConfig();
      if (res.restart_required.length > 0) {
        notify(
          `Konfigurasi tersimpan (${res.written.length} kunci). Beberapa layanan perlu restart.`,
          'warn',
        );
      } else {
        notify(`Konfigurasi tersimpan (${res.written.length} kunci).`, 'success');
      }
      return res;
    } catch (err) {
      notify(`Gagal menyimpan .env: ${String(err)}`, 'error');
      return null;
    } finally {
      setSavingConfig(false);
    }
  }, [draft, notify, refreshConfig]);

  const withServiceBusy = useCallback(
    async (id: ServiceId, action: () => Promise<void>, successMsg: string) => {
      setBusyServices((prev) => ({ ...prev, [id]: true }));
      try {
        await action();
        const snaps = await getServicesSnapshot();
        if (snaps.length > 0) setServices(snaps);
        notify(successMsg, 'success');
      } catch (err) {
        notify(`Gagal menjalankan aksi pada ${SERVICE_LABELS[id]}: ${String(err)}`, 'error');
      } finally {
        setBusyServices((prev) => ({ ...prev, [id]: false }));
      }
    },
    [notify],
  );

  const handleStartService = useCallback(
    (id: ServiceId) => withServiceBusy(id, () => startService(id), `${SERVICE_LABELS[id]} dinyalakan.`),
    [withServiceBusy],
  );

  const handleStopService = useCallback(
    (id: ServiceId) => withServiceBusy(id, () => stopService(id), `${SERVICE_LABELS[id]} dihentikan.`),
    [withServiceBusy],
  );

  const handleRestartService = useCallback(
    (id: ServiceId) => withServiceBusy(id, () => restartService(id), `${SERVICE_LABELS[id]} di-restart.`),
    [withServiceBusy],
  );

  const handleStartAll = useCallback(async () => {
    setBatchBusy('start');
    try {
      await startAllServices();
      const snaps = await getServicesSnapshot();
      if (snaps.length > 0) setServices(snaps);
      notify('Urutan Start All selesai dijalankan.', 'success');
    } catch (err) {
      notify(`Start All gagal: ${String(err)}`, 'error');
    } finally {
      setBatchBusy(null);
    }
  }, [notify]);

  const handleStopAll = useCallback(async () => {
    setBatchBusy('stop');
    try {
      await stopAllServices();
      const snaps = await getServicesSnapshot();
      if (snaps.length > 0) setServices(snaps);
      notify('Semua layanan telah dihentikan.', 'info');
    } catch (err) {
      notify(`Stop All gagal: ${String(err)}`, 'error');
    } finally {
      setBatchBusy(null);
    }
  }, [notify]);

  const handleClearLogs = useCallback(
    async (id: LogServiceId | null) => {
      try {
        await clearServiceLogs(id);
        setLogs((prev) => (id ? prev.filter((item) => item.service !== id) : []));
        notify('Log berhasil dibersihkan.', 'info');
      } catch (err) {
        notify(`Gagal membersihkan log: ${String(err)}`, 'error');
      }
    },
    [notify],
  );

  const handleUpdateDevWatcher = useCallback(
    async (cfg: DevWatcherConfig) => {
      try {
        await setDevWatcherConfig(cfg);
        setSystemFlags((prev) => ({ ...prev, dev_watcher: cfg }));
        notify('Pengaturan Developer Auto-Reload diperbarui.', 'success');
      } catch (err) {
        notify(`Gagal memperbarui auto-reload: ${String(err)}`, 'error');
      }
    },
    [notify],
  );

  const handleUpdatePetRuntime = useCallback(
    async (rt: PetRuntime) => {
      try {
        await setPetRuntime(rt);
        setSystemFlags((prev) => ({ ...prev, pet_runtime: rt }));
        notify(`Runtime Desktop Pet diubah ke ${rt === 'tauri' ? 'Tauri v2' : 'Electron Fallback'}.`, 'success');
      } catch (err) {
        notify(`Gagal mengubah runtime Desktop Pet: ${String(err)}`, 'error');
      }
    },
    [notify],
  );

  const handleUpdateAutoStartOnLaunch = useCallback(
    async (enabled: boolean) => {
      try {
        await setAutoStartOnLaunch(enabled);
        setSystemFlags((prev) => ({ ...prev, auto_start_on_launch: enabled }));
        notify(
          enabled
            ? 'Auto-Start layanan saat Mooie AI.exe dibuka diaktifkan.'
            : 'Auto-Start dinonaktifkan. Control Center akan terbuka dalam mode siaga.',
          'success',
        );
      } catch (err) {
        notify(`Gagal memperbarui pengaturan peluncuran: ${String(err)}`, 'error');
      }
    },
    [notify],
  );

  const runningCount = useMemo(
    () => services.filter((s) => s.status === 'running').length,
    [services],
  );

  const { errorCountTotal, errorCountByService } = useMemo(() => {
    const counts: Record<LogServiceId, number> = {
      server: 0,
      desktop_pet: 0,
      game_watcher: 0,
      discord_bot: 0,
      build: 0,
    };
    let total = 0;
    for (const row of logs) {
      if (row.level === 'error') {
        total += 1;
        counts[row.service] = (counts[row.service] ?? 0) + 1;
      }
    }
    return { errorCountTotal: total, errorCountByService: counts };
  }, [logs]);

  const dirtyCount = Object.keys(draft).length;

  return {
    services,
    busyServices,
    batchBusy,
    runningCount,
    logs,
    errorCountTotal,
    errorCountByService,
    entriesMap,
    draft,
    dirtyCount,
    savingConfig,
    lastSaveResult,
    systemFlags,
    toasts,
    notify,
    dismissToast,
    getValue,
    getEntry,
    setField,
    setFields,
    discardDraft,
    commitDraft,
    clearSaveResult,
    refreshConfig,
    handleStartService,
    handleStopService,
    handleRestartService,
    handleStartAll,
    handleStopAll,
    handleClearLogs,
    handleUpdateDevWatcher,
    handleUpdatePetRuntime,
    handleUpdateAutoStartOnLaunch,
  };
}
