import type { LogServiceId, NavGroup, PageId, ServiceId } from '../types/mooie';

export const SERVICE_LABELS: Record<ServiceId, string> = {
  server: 'Server (:8000)',
  desktop_pet: 'Desktop Pet',
  game_watcher: 'Game Watcher (:8001)',
  discord_bot: 'Discord Bot',
};

export const LOG_SERVICE_LABELS: Record<LogServiceId, string> = {
  ...SERVICE_LABELS,
  build: 'Build Desktop Pet',
};

export const SERVICE_DESCRIPTIONS: Record<ServiceId, string> = {
  server: 'HTTP/WS inti, memori companion, skills, dan jembatan Desktop Pet.',
  desktop_pet: 'Avatar 3D VRM overlay pada desktop Windows (Tauri v2 / Electron).',
  game_watcher: 'Voice VAD hands-free, YouTube Live Co-Host, dan pemantau layar game.',
  discord_bot: 'Bot teks & suara Discord yang terhubung ke memori Mooie.',
};

export const SECRET_KEYS = new Set<string>([
  'NINEROUTER_API_KEY',
  'GROQ_API_KEY',
  'FISH_API_KEY',
  'FISH_MODEL_ID',
  'DISCORD_BOT_TOKEN',
]);

export const VAD_STT_DEFAULTS: Record<string, string> = {
  VAD_SILENCE_TIMEOUT: '1.0',
  VAD_ENERGY_THRESHOLD: '0.0055',
  VAD_MAX_SPEECH_TIMEOUT: '90.0',
  VAD_NOISE_RATIO: '2.2',
  VAD_BAND_RATIO: '0.30',
  VAD_HARMONY_MIN: '0.30',
  VAD_THRESHOLD_MAX: '0.045',
  VAD_SPECTRAL_BAND: '0.55',
  VAD_SPECTRAL_FLOOR_RATIO: '1.2',
  VAD_SEGMENT_BAND_MIN: '0.30',
  VAD_VOICE_GAP_TIMEOUT: '3.0',
  VAD_VOICED_BAND_MIN: '0.30',
  VAD_MIN_VOICED_RATIO: '0.20',
  VAD_BREATH_BAND: '0.30',
  VAD_BREATH_FLOOR_RATIO: '2.0',
  VAD_BREATH_MAX_GAP: '3.0',
  STT_NOISE_GATE_BAND: '0.12',
  STT_HIGHPASS_HZ: '200',
  STT_MIN_AUDIO_SECONDS: '0.8',
  STT_MIN_VOICED_RATIO: '0.05',
  STT_NO_SPEECH_MAX: '0.6',
  STT_HALLUCINATION_MAX_SECONDS: '4.0',
  STT_PROMPT: 'Percakapan santai bahasa Indonesia bersama Mooie.',
  STT_HALLUCINATION_BLOCKLIST:
    'selamat menikmati|terima kasih|thank you|thanks for watching|thank you for watching|subtitles by|subtitle by|sampai jumpa|...',
};

export const ENV_DEFAULTS: Record<string, string> = {
  NINEROUTER_BASE_URL: 'http://localhost:20128/v1',
  NINEROUTER_API_KEY: '',
  LLM_MODEL: 'Vibe-Combos',
  VLM_MODEL: 'Vibe-Combos',
  GROQ_API_KEY: '',
  FISH_API_KEY: '',
  FISH_MODEL_ID: '',
  FISH_TTS_ENGINE: 's2.1-pro-free',
  TTS_SPEED: '1.0',
  DISCORD_BOT_TOKEN: '',
  ALLOW_USER_NAME_MENTION: 'false',
  USER_NAME: '',
  USER_FILTER_NAMES: '',
  ENABLE_SUBCONSCIOUS_IDLE: 'true',
  SUBCONSCIOUS_IDLE_MINUTES: '7.0',
  SUBCONSCIOUS_MAX_BURST: '1',
  AUTO_DELETE_DAYS: '7',
  YOUTUBE_LIVE_URL: '',
  YOUTUBE_CHAT_ENABLED: 'false',
  YOUTUBE_CHAT_INTERVAL: '25.0',
  YOUTUBE_CHAT_ONLY_MENTION: 'false',
  SLEEP_ENABLED: 'true',
  SLEEP_START: '23:59',
  SLEEP_END: '04:30',
  SLEEP_REPLY_COOLDOWN_MINUTES: '30',
  SLEEP_RETURN_IDLE_MINUTES: '30',
  VOICE_MODE: 'turn_based',
  VOICE_DUPLEX_PREFETCH: 'true',
  VOICE_DUPLEX_ENERGY_RATIO: '3.2',
  VOICE_DUPLEX_MAX_FALSE_BARGEINS: '5',
  MIC_MODE: 'continuous',
  MIC_FAN_FILTER: 'true',
  MIC_AUTO_GAIN: 'true',
  AUDIO_INPUT_DEVICE: '',
  TARGET_MONITOR: '2',
  CAPTURE_WIDTH: '1280',
  CAPTURE_HEIGHT: '720',
  CAPTURE_QUALITY: '75',
  GAMEWATCHER_REALTIME_SPEAK: 'false',
  STATIC_DIFF_THRESHOLD: '1.5',
  AFK_CYCLES_TRIGGER: '4',
  PIANO_ENABLED: 'false',
  PIANO_URL: 'https://www.onlinepianist.com/virtual-piano',
  PIANO_BPM: '100',
  BROWSER_ENGINE: 'auto',
  BROWSER_HEADLESS: 'false',
  BROWSER_EPHEMERAL: 'true',
  BROWSER_KILLSWITCH_KEY: 'ctrl+alt+x',
  WEEKLY_BACKUP_ENABLED: 'true',
  BACKUP_INTERVAL_DAYS: '7',
  BACKUP_MAX_KEEP: '8',
  BACKUP_DEST_DIR: './berisi backup file/weekly',
  ...VAD_STT_DEFAULTS,
};

export const NAV_GROUPS: NavGroup[] = [
  {
    id: 'studio',
    label: 'Studio Deck',
    items: [
      { id: 'studio-services', label: 'Services & Control' },
      { id: 'studio-telemetry', label: 'Live Status & Memory' },
    ],
  },
  {
    id: 'console',
    label: 'Live Console',
    items: [
      { id: 'console-all', label: 'All Logs', serviceFilter: null },
      { id: 'console-server', label: 'Server (:8000)', serviceFilter: 'server' },
      { id: 'console-desktop-pet', label: 'Desktop Pet', serviceFilter: 'desktop_pet' },
      { id: 'console-game-watcher', label: 'Game Watcher (:8001)', serviceFilter: 'game_watcher' },
      { id: 'console-discord-bot', label: 'Discord Bot', serviceFilter: 'discord_bot' },
    ],
  },
  {
    id: 'stream',
    label: 'Stream & Persona',
    items: [
      { id: 'stream-youtube', label: 'YouTube Live Co-Host' },
      { id: 'stream-identity', label: 'Identity & Idle' },
      { id: 'stream-avatar', label: 'Avatar & Sleep' },
    ],
  },
  {
    id: 'voice',
    label: 'Voice & Audio',
    items: [
      { id: 'voice-mic', label: 'Mic & Voice Mode' },
      { id: 'voice-vad', label: 'VAD & Anti-Hallucination' },
    ],
  },
  {
    id: 'system',
    label: 'System & Skills',
    items: [
      { id: 'system-game', label: 'Game Watcher & Admin' },
      { id: 'system-skills', label: 'Skills & Maintenance' },
      { id: 'system-dev', label: 'Developer Tools' },
      { id: 'system-vault', label: 'API Vault' },
    ],
  },
];

export function findBreadcrumb(pageId: PageId): { group: string; page: string } {
  for (const group of NAV_GROUPS) {
    const found = group.items.find((item) => item.id === pageId);
    if (found) {
      return { group: group.label, page: found.label };
    }
  }
  return { group: 'Studio Deck', page: 'Services & Control' };
}

export function isConsolePage(pageId: PageId): boolean {
  return pageId.startsWith('console-');
}

export function pageToLogFilter(pageId: PageId): LogServiceId | null {
  switch (pageId) {
    case 'console-server':
      return 'server';
    case 'console-desktop-pet':
      return 'desktop_pet';
    case 'console-game-watcher':
      return 'game_watcher';
    case 'console-discord-bot':
      return 'discord_bot';
    default:
      return null;
  }
}

export function parseBool(raw: string | undefined, fallback = false): boolean {
  if (raw === undefined || raw === null || raw === '') return fallback;
  const v = raw.trim().toLowerCase();
  if (['true', '1', 'yes', 'on'].includes(v)) return true;
  if (['false', '0', 'no', 'off'].includes(v)) return false;
  return fallback;
}

export function formatUptime(secs: number): string {
  if (!secs || secs <= 0) return '--';
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  const s = Math.floor(secs % 60);
  if (h > 0) return `${h}j ${String(m).padStart(2, '0')}m`;
  if (m > 0) return `${m}m ${String(s).padStart(2, '0')}d`;
  return `${s}d`;
}

export function formatMemoryMb(mb: number): string {
  if (!mb || mb <= 0) return '--';
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(1)} MB`;
}

export function formatLogTime(tsMs: number): string {
  const d = new Date(tsMs);
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const ss = String(d.getSeconds()).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}
