import { invoke } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';
import { ENV_DEFAULTS, SECRET_KEYS, SERVICE_LABELS } from './envMeta';
import type {
  DevWatcherConfig,
  EnvEntry,
  LoadConfigResponse,
  LogEntry,
  LogServiceId,
  NineRouterTestResult,
  PetRuntime,
  ProxyMethod,
  ProxyResponse,
  ProxyTarget,
  SaveConfigResult,
  ServiceId,
  ServiceSnapshot,
  SystemFlags,
  VoiceStatus,
  YouTubeStatus,
} from '../types/mooie';

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

export function isTauriRuntime(): boolean {
  return typeof window !== 'undefined' && typeof window.__TAURI_INTERNALS__ !== 'undefined';
}

/* --------------------------------------------------------------------------
 * Graceful Browser-Dev Mock Fallback (active only when running in plain Vite)
 * -------------------------------------------------------------------------- */

const mockServiceListeners = new Set<(snaps: ServiceSnapshot[]) => void>();
const mockLogListeners = new Set<(entry: LogEntry) => void>();

const mockServices: Record<ServiceId, ServiceSnapshot> = {
  server: {
    id: 'server',
    label: SERVICE_LABELS.server,
    status: 'stopped',
    pid: null,
    uptime_secs: 0,
    memory_mb: 0,
    port: 8000,
    last_exit_code: null,
  },
  desktop_pet: {
    id: 'desktop_pet',
    label: SERVICE_LABELS.desktop_pet,
    status: 'stopped',
    pid: null,
    uptime_secs: 0,
    memory_mb: 0,
    port: null,
    last_exit_code: null,
  },
  game_watcher: {
    id: 'game_watcher',
    label: SERVICE_LABELS.game_watcher,
    status: 'stopped',
    pid: null,
    uptime_secs: 0,
    memory_mb: 0,
    port: 8001,
    last_exit_code: null,
  },
  discord_bot: {
    id: 'discord_bot',
    label: SERVICE_LABELS.discord_bot,
    status: 'stopped',
    pid: null,
    uptime_secs: 0,
    memory_mb: 0,
    port: null,
    last_exit_code: null,
  },
};

const mockLogs: LogEntry[] = [
  {
    service: 'server',
    stream: 'stdout',
    line: '[preview] Mode pratinjau browser aktif (Tauri runtime tidak terdeteksi).',
    ts_ms: Date.now() - 4000,
    level: 'info',
  },
];

const mockEnvValues: Record<string, string> = {
  ...ENV_DEFAULTS,
};

let mockSystemFlags: SystemFlags = {
  is_admin: false,
  workspace_root: './workspace',
  dev_watcher: {
    enabled: false,
    server: false,
    game_watcher: false,
    discord_bot: false,
  },
  pet_runtime: 'tauri',
  auto_start_on_launch: true,
};

const mockVoiceStatus: VoiceStatus = {
  mic_muted: false,
  listening: true,
  speaking: false,
  processing: false,
  sleeping: false,
  realtime_monitor: false,
  genshin_auto_active: false,
  youtube_connected: false,
};

const mockYoutubeStatus: YouTubeStatus = {
  enabled: false,
  running: false,
  url: '',
  video_id: null,
  queue_size: 0,
  interval: 25,
  only_mention: false,
};

function emitMockServices(): void {
  const list = Object.values(mockServices).map((item) => ({ ...item }));
  for (const cb of mockServiceListeners) {
    cb(list);
  }
}

function pushMockLog(service: LogServiceId, line: string, level: LogEntry['level'] = 'info'): void {
  const entry: LogEntry = {
    service,
    stream: level === 'error' ? 'stderr' : 'stdout',
    line,
    ts_ms: Date.now(),
    level,
  };
  mockLogs.push(entry);
  if (mockLogs.length > 2000) mockLogs.shift();
  for (const cb of mockLogListeners) {
    cb(entry);
  }
}

function setMockRunning(id: ServiceId, running: boolean): void {
  const snap = mockServices[id];
  if (running) {
    snap.status = 'running';
    snap.pid = 14000 + Math.floor(Math.random() * 5000);
    snap.uptime_secs = 12;
    snap.memory_mb = id === 'desktop_pet' ? 148.4 : id === 'server' ? 112.6 : 84.2;
    snap.last_exit_code = null;
    pushMockLog(id, `[preview] Layanan ${id} berjalan (PID ${snap.pid}).`);
  } else {
    snap.status = 'stopped';
    snap.pid = null;
    snap.uptime_secs = 0;
    snap.memory_mb = 0;
    snap.last_exit_code = 0;
    pushMockLog(id, `[preview] Layanan ${id} dihentikan.`);
  }
  emitMockServices();
}

const RESTART_REQUIRED_KEYS = new Set([
  'PORT',
  'WS_PORT',
  'GAMEWATCHER_PORT',
  'DISCORD_BOT_TOKEN',
  'NINEROUTER_BASE_URL',
  'NINEROUTER_API_KEY',
  'GROQ_API_KEY',
  'FISH_API_KEY',
]);

async function mockProxyRequest<T>(
  target: ProxyTarget,
  method: ProxyMethod,
  path: string,
  body?: unknown,
): Promise<ProxyResponse<T>> {
  if (target === 'game_watcher') {
    if (path === '/api/voice_status') {
      return { status: 200, body: { ...mockVoiceStatus } as unknown as T };
    }
    if (path === '/api/youtube/status') {
      return { status: 200, body: { ...mockYoutubeStatus } as unknown as T };
    }
    if (path === '/api/youtube/connect' && method === 'POST') {
      const payload = (body as { url?: string; interval?: number; only_mention?: boolean }) || {};
      const url = (payload.url || '').trim();
      if (!url) {
        return { status: 400, body: { ok: false, error: 'URL YouTube wajib diisi.' } as unknown as T };
      }
      mockYoutubeStatus.url = url;
      mockYoutubeStatus.video_id = url.slice(-11);
      mockYoutubeStatus.running = true;
      mockYoutubeStatus.enabled = true;
      if (typeof payload.interval === 'number') mockYoutubeStatus.interval = payload.interval;
      if (typeof payload.only_mention === 'boolean') mockYoutubeStatus.only_mention = payload.only_mention;
      mockVoiceStatus.youtube_connected = true;
      return { status: 200, body: { ok: true, ...mockYoutubeStatus } as unknown as T };
    }
    if (path === '/api/youtube/disconnect' && method === 'POST') {
      mockYoutubeStatus.running = false;
      mockYoutubeStatus.queue_size = 0;
      mockVoiceStatus.youtube_connected = false;
      return { status: 200, body: { ok: true, ...mockYoutubeStatus } as unknown as T };
    }
    if (path === '/api/audio/devices') {
      return {
        status: 200,
        body: {
          devices: [
            { index: 1, name: 'Default Microphone Array (Preview)', channels: 2, is_default: true },
            { index: 2, name: 'USB Studio Condenser Mic (Preview)', channels: 1, is_default: false },
          ],
          selected: mockEnvValues.AUDIO_INPUT_DEVICE || 1,
        } as unknown as T,
      };
    }
    if (path === '/api/toggle_voice') {
      mockVoiceStatus.mic_muted = !mockVoiceStatus.mic_muted;
      return { status: 200, body: { ok: true, mic_muted: mockVoiceStatus.mic_muted } as unknown as T };
    }
    if (path === '/api/toggle_sleep') {
      mockVoiceStatus.sleeping = !mockVoiceStatus.sleeping;
      return { status: 200, body: { ok: true, sleeping: mockVoiceStatus.sleeping } as unknown as T };
    }
    if (path === '/api/toggle_realtime') {
      mockVoiceStatus.realtime_monitor = !mockVoiceStatus.realtime_monitor;
      return { status: 200, body: { ok: true, realtime_monitor: mockVoiceStatus.realtime_monitor } as unknown as T };
    }
    if (path === '/api/toggle_game_agent') {
      mockVoiceStatus.genshin_auto_active = !mockVoiceStatus.genshin_auto_active;
      return { status: 200, body: { ok: true, genshin_auto_active: mockVoiceStatus.genshin_auto_active } as unknown as T };
    }
    if (path === '/api/stop_game_agent') {
      mockVoiceStatus.genshin_auto_active = false;
      return { status: 200, body: { ok: true } as unknown as T };
    }
    return { status: 200, body: { ok: true, path } as unknown as T };
  }

  // target === 'server'
  if (path === '/api/health') {
    return {
      status: 200,
      body: { status: 'ok', app: 'Mooie Server', port: 8000, pet_clients: 1 } as unknown as T,
    };
  }
  if (path === '/api/pet/status') {
    return {
      status: 200,
      body: { status: 'ok', is_speaking: false, clients: 1 } as unknown as T,
    };
  }
  if (path === '/api/companion/overview') {
    return {
      status: 200,
      body: {
        status: 'ok',
        is_local: true,
        affection: {
          interaction_count: 142,
          affection_score: 78,
          affection_level: 4,
          last_interaction: new Date().toISOString(),
          days_known: 21,
        },
        topics: [
          { category: 'game', item: 'Genshin Impact', affinity_score: 0.91, depth_level: 3, interaction_count: 18 },
          { category: 'music', item: 'Piano Akustik', affinity_score: 0.84, depth_level: 2, interaction_count: 11 },
        ],
        journals: [
          {
            entry_date: new Date().toISOString().slice(0, 10),
            summary: 'Sesi uji pratinjau Control Center berjalan lancar.',
            mood: 'tenang',
          },
        ],
        history: [],
      } as unknown as T,
    };
  }
  if (path === '/api/browser/status') {
    return {
      status: 200,
      body: {
        status: 'ok',
        result: { success: true, message: 'Browser siaga (preview)', data: { running: false, aborted: false } },
      } as unknown as T,
    };
  }
  if (path === '/api/skills/list') {
    return {
      status: 200,
      body: {
        status: 'ok',
        skills: [
          { name: 'backup', version: '1.0.0', description: 'Backup mingguan otomatis dengan DPAPI', enabled: true },
          { name: 'browser', version: '1.0.0', description: 'Otomasi browser Playwright', enabled: true },
          { name: 'coding', version: '1.0.0', description: 'Coding Agent workspace', enabled: true },
          { name: 'piano', version: '1.0.0', description: 'Pemain Piano Virtual', enabled: false },
        ],
      } as unknown as T,
    };
  }
  if (path === '/api/coding/projects') {
    return {
      status: 200,
      body: {
        status: 'ok',
        result: {
          success: true,
          message: 'Ditemukan 1 proyek.',
          data: {
            projects: [{ name: 'sample_app', path: './workspace/projects/sample_app', language: 'python' }],
          },
        },
      } as unknown as T,
    };
  }
  return { status: 200, body: { status: 'ok', result: { success: true, message: 'Perintah berhasil (preview).' } } as unknown as T };
}

/* --------------------------------------------------------------------------
 * Typed Tauri IPC Wrappers (exact contract match)
 * -------------------------------------------------------------------------- */

export async function getServicesSnapshot(): Promise<ServiceSnapshot[]> {
  if (!isTauriRuntime()) {
    return Object.values(mockServices).map((item) => ({ ...item }));
  }
  return invoke<ServiceSnapshot[]>('get_services_snapshot');
}

export async function startService(id: ServiceId): Promise<void> {
  if (!isTauriRuntime()) {
    setMockRunning(id, true);
    return;
  }
  await invoke('start_service', { id });
}

export async function stopService(id: ServiceId): Promise<void> {
  if (!isTauriRuntime()) {
    setMockRunning(id, false);
    return;
  }
  await invoke('stop_service', { id });
}

export async function restartService(id: ServiceId): Promise<void> {
  if (!isTauriRuntime()) {
    setMockRunning(id, false);
    setMockRunning(id, true);
    return;
  }
  await invoke('restart_service', { id });
}

export async function startAllServices(): Promise<void> {
  if (!isTauriRuntime()) {
    (['server', 'desktop_pet', 'game_watcher', 'discord_bot'] as ServiceId[]).forEach((id) =>
      setMockRunning(id, true),
    );
    return;
  }
  await invoke('start_all_services');
}

export async function stopAllServices(): Promise<void> {
  if (!isTauriRuntime()) {
    (['discord_bot', 'game_watcher', 'desktop_pet', 'server'] as ServiceId[]).forEach((id) =>
      setMockRunning(id, false),
    );
    return;
  }
  await invoke('stop_all_services');
}

export async function getServiceLogs(id: LogServiceId | null, limit = 2000): Promise<LogEntry[]> {
  if (!isTauriRuntime()) {
    const filtered = id ? mockLogs.filter((l) => l.service === id) : mockLogs;
    return filtered.slice(-limit);
  }
  return invoke<LogEntry[]>('get_service_logs', { id, limit });
}

export async function clearServiceLogs(id: LogServiceId | null): Promise<void> {
  if (!isTauriRuntime()) {
    if (!id) {
      mockLogs.length = 0;
    } else {
      for (let i = mockLogs.length - 1; i >= 0; i -= 1) {
        if (mockLogs[i].service === id) mockLogs.splice(i, 1);
      }
    }
    return;
  }
  await invoke('clear_service_logs', { id });
}

export async function rebuildDesktopPet(): Promise<void> {
  if (!isTauriRuntime()) {
    pushMockLog('build', '[preview] Memulai rebuild Desktop Pet Tauri...');
    pushMockLog('build', '[preview] Build selesai (mode pratinjau).');
    return;
  }
  await invoke('rebuild_desktop_pet');
}

export async function loadConfig(): Promise<LoadConfigResponse> {
  if (!isTauriRuntime()) {
    const entries: EnvEntry[] = Object.entries(mockEnvValues).map(([key, value]) => {
      const secret = SECRET_KEYS.has(key);
      return {
        key,
        value: secret ? '' : value,
        secret,
        has_value: value.trim().length > 0,
        in_file: true,
      };
    });
    return { entries };
  }
  return invoke<LoadConfigResponse>('load_config');
}

export async function revealSecret(key: string): Promise<string> {
  if (!isTauriRuntime()) {
    return mockEnvValues[key] || '';
  }
  return invoke<string>('reveal_secret', { key });
}

export async function saveConfig(updates: Record<string, string>): Promise<SaveConfigResult> {
  if (!isTauriRuntime()) {
    const written = Object.keys(updates);
    for (const [k, v] of Object.entries(updates)) {
      mockEnvValues[k] = v;
    }
    const restartRequired: string[] = [];
    if (written.some((k) => RESTART_REQUIRED_KEYS.has(k))) {
      if (written.includes('DISCORD_BOT_TOKEN')) restartRequired.push('discord_bot');
      if (written.some((k) => k !== 'DISCORD_BOT_TOKEN' && RESTART_REQUIRED_KEYS.has(k))) {
        restartRequired.push('server');
      }
    }
    return {
      written,
      hot_reloaded: ['server', 'game_watcher'],
      restart_required: restartRequired,
    };
  }
  return invoke<SaveConfigResult>('save_config', { updates });
}

export async function listVrmFiles(): Promise<string[]> {
  if (!isTauriRuntime()) {
    return ['Mooie_Avatar.vrm', 'Mooie_Hangout_Avatar.vrm'];
  }
  return invoke<string[]>('list_vrm_files');
}

export async function testNineRouterConnection(): Promise<NineRouterTestResult> {
  if (!isTauriRuntime()) {
    return {
      ok: true,
      status: 200,
      message: 'Endpoint 9router merespons normal (mode pratinjau).',
    };
  }
  return invoke<NineRouterTestResult>('test_ninerouter_connection');
}

export async function proxyMooieRequest<T = unknown>(params: {
  target: ProxyTarget;
  method: ProxyMethod;
  path: string;
  body?: unknown | null;
}): Promise<ProxyResponse<T>> {
  if (!isTauriRuntime()) {
    return mockProxyRequest<T>(params.target, params.method, params.path, params.body);
  }
  return invoke<ProxyResponse<T>>('proxy_mooie_request', {
    target: params.target,
    method: params.method,
    path: params.path,
    body: params.body ?? null,
  });
}

export async function getSystemFlags(): Promise<SystemFlags> {
  if (!isTauriRuntime()) {
    return {
      ...mockSystemFlags,
      dev_watcher: { ...mockSystemFlags.dev_watcher },
    };
  }
  return invoke<SystemFlags>('get_system_flags');
}

export async function relaunchAsAdmin(): Promise<void> {
  if (!isTauriRuntime()) {
    mockSystemFlags = { ...mockSystemFlags, is_admin: true };
    return;
  }
  await invoke('relaunch_as_admin');
}

export async function setDevWatcherConfig(config: DevWatcherConfig): Promise<void> {
  if (!isTauriRuntime()) {
    mockSystemFlags = {
      ...mockSystemFlags,
      dev_watcher: { ...config },
    };
    return;
  }
  await invoke('set_dev_watcher_config', { config });
}

export async function setPetRuntime(runtime: PetRuntime): Promise<void> {
  if (!isTauriRuntime()) {
    mockSystemFlags = { ...mockSystemFlags, pet_runtime: runtime };
    return;
  }
  await invoke('set_pet_runtime', { runtime });
}

export async function setAutoStartOnLaunch(enabled: boolean): Promise<void> {
  if (!isTauriRuntime()) {
    mockSystemFlags = { ...mockSystemFlags, auto_start_on_launch: enabled };
    return;
  }
  await invoke('set_auto_start_on_launch', { enabled });
}

export async function listenServiceStatus(
  handler: (snapshots: ServiceSnapshot[]) => void,
): Promise<UnlistenFn> {
  if (!isTauriRuntime()) {
    mockServiceListeners.add(handler);
    return () => {
      mockServiceListeners.delete(handler);
    };
  }
  return listen<ServiceSnapshot[]>('service-status', (event) => {
    handler(event.payload);
  });
}

export async function listenServiceLog(
  handler: (entry: LogEntry) => void,
): Promise<UnlistenFn> {
  if (!isTauriRuntime()) {
    mockLogListeners.add(handler);
    return () => {
      mockLogListeners.delete(handler);
    };
  }
  return listen<LogEntry>('service-log', (event) => {
    handler(event.payload);
  });
}
