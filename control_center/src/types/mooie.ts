export type ServiceId = 'server' | 'desktop_pet' | 'game_watcher' | 'discord_bot';
export type LogServiceId = ServiceId | 'build';

export type ServiceStatus =
  | 'stopped'
  | 'starting'
  | 'running'
  | 'restarting'
  | 'crashed';

export interface ServiceSnapshot {
  id: ServiceId;
  label: string;
  status: ServiceStatus;
  pid: number | null;
  uptime_secs: number;
  memory_mb: number;
  port: number | null;
  last_exit_code: number | null;
}

export type LogLevel = 'info' | 'warn' | 'error';

export interface LogEntry {
  service: LogServiceId;
  stream: 'stdout' | 'stderr';
  line: string;
  ts_ms: number;
  level: LogLevel;
}

export interface EnvEntry {
  key: string;
  value: string;
  secret: boolean;
  has_value: boolean;
  in_file: boolean;
}

export interface LoadConfigResponse {
  entries: EnvEntry[];
}

export interface SaveConfigResult {
  written: string[];
  hot_reloaded: string[];
  restart_required: string[];
}

export interface DevWatcherConfig {
  enabled: boolean;
  server: boolean;
  game_watcher: boolean;
  discord_bot: boolean;
}

export type PetRuntime = 'tauri' | 'electron';

export interface SystemFlags {
  is_admin: boolean;
  workspace_root: string;
  dev_watcher: DevWatcherConfig;
  pet_runtime: PetRuntime;
  auto_start_on_launch: boolean;
}

export interface NineRouterTestResult {
  ok: boolean;
  status: number;
  message: string;
}

export type ProxyTarget = 'server' | 'game_watcher';
export type ProxyMethod = 'GET' | 'POST';

export interface ProxyResponse<T = unknown> {
  status: number;
  body: T;
}

/* Python Bridge Telemetry & Control Payloads */

export interface VoiceStatus {
  mic_muted: boolean;
  listening: boolean;
  speaking: boolean;
  processing: boolean;
  sleeping: boolean;
  realtime_monitor: boolean;
  genshin_auto_active: boolean;
  youtube_connected: boolean;
}

export interface YouTubeStatus {
  enabled: boolean;
  running: boolean;
  url: string;
  video_id: string | null;
  queue_size: number;
  interval: number;
  only_mention: boolean;
}

export interface AudioDevice {
  index: number;
  name: string;
  channels: number;
  is_default: boolean;
}

export interface AudioDevicesResponse {
  devices: AudioDevice[];
  selected: string | number | null;
}

export interface ServerHealthResponse {
  status: string;
  app?: string;
  port?: number;
  pet_clients?: number;
}

export interface PetStatusResponse {
  status: string;
  is_speaking: boolean;
  clients: number;
}

export interface AffectionInfo {
  interaction_count?: number;
  affection_score?: number;
  affection_level?: number;
  last_interaction?: string | null;
  days_known?: number;
}

export interface CompanionTopic {
  category?: string;
  item?: string;
  affinity_score?: number;
  opinion?: string;
  last_mentioned?: string;
  interaction_count?: number;
  depth_level?: number;
}

export interface CompanionJournal {
  entry_date?: string;
  date?: string;
  summary?: string;
  topics?: string | string[];
  mood?: string;
  created_at?: string;
}

export interface CompanionOverview {
  status: string;
  is_local?: boolean;
  affection?: AffectionInfo;
  topics?: CompanionTopic[];
  journals?: CompanionJournal[];
  history?: Array<{ role: string; content: string }>;
  pending_coding_plan?: {
    project_name: string;
    language: string;
    staged_files: string[];
  } | null;
}

export interface SkillListItem {
  name: string;
  version?: string;
  description?: string;
  enabled?: boolean;
  permissions?: string[];
}

export interface SkillsListResponse {
  status: string;
  skills?: SkillListItem[];
}

export interface BrowserStatusResponse {
  status: string;
  result?: {
    success?: boolean;
    message?: string;
    data?: Record<string, unknown>;
  };
  message?: string;
}

export interface CodingProject {
  name: string;
  path: string;
  language: string;
}

export interface CodingProjectsResponse {
  status: string;
  result?: {
    success?: boolean;
    message?: string;
    data?: {
      projects?: CodingProject[];
    };
  };
  message?: string;
}

/* Navigation */

export type PageId =
  | 'studio-services'
  | 'studio-telemetry'
  | 'console-all'
  | 'console-server'
  | 'console-desktop-pet'
  | 'console-game-watcher'
  | 'console-discord-bot'
  | 'stream-youtube'
  | 'stream-identity'
  | 'stream-avatar'
  | 'voice-mic'
  | 'voice-vad'
  | 'system-game'
  | 'system-skills'
  | 'system-dev'
  | 'system-vault';

export interface NavItem {
  id: PageId;
  label: string;
  serviceFilter?: LogServiceId | null;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export interface ToastNotice {
  id: number;
  tone: 'info' | 'success' | 'warn' | 'error';
  message: string;
}
