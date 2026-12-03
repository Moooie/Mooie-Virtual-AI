import { useCallback, useEffect, useState } from 'react';
import {
  Camera,
  Gamepad2,
  Loader2,
  Monitor,
  OctagonAlert,
  Shield,
  ShieldCheck,
} from 'lucide-react';
import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';
import { proxyMooieRequest, relaunchAsAdmin } from '../../lib/tauriApi';
import type { VoiceStatus } from '../../types/mooie';

interface GameAdminPageProps {
  store: AppStore;
}

export function GameAdminPage({ store }: GameAdminPageProps) {
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const gwRunning =
    store.services.find((s) => s.id === 'game_watcher')?.status === 'running';
  const isAdmin = store.systemFlags.is_admin;

  const targetMonitor = store.getValue('TARGET_MONITOR');
  const captureWidth = store.getValue('CAPTURE_WIDTH');
  const captureHeight = store.getValue('CAPTURE_HEIGHT');
  const captureQuality = store.getValue('CAPTURE_QUALITY');
  const realtimeSpeak = parseBool(store.getValue('GAMEWATCHER_REALTIME_SPEAK'), false);
  const staticDiff = store.getValue('STATIC_DIFF_THRESHOLD');
  const afkCycles = store.getValue('AFK_CYCLES_TRIGGER');

  const pollStatus = useCallback(async () => {
    if (!gwRunning) {
      setVoice(null);
      return;
    }
    try {
      const res = await proxyMooieRequest<VoiceStatus>({
        target: 'game_watcher',
        method: 'GET',
        path: '/api/voice_status',
      });
      if (res.status < 300) setVoice(res.body);
    } catch {
      setVoice(null);
    }
  }, [gwRunning]);

  useEffect(() => {
    void pollStatus();
    const timer = window.setInterval(() => {
      void pollStatus();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [pollStatus]);

  async function runGwAction(key: string, path: string, successMessage: string) {
    setBusyAction(key);
    try {
      const res = await proxyMooieRequest({
        target: 'game_watcher',
        method: 'POST',
        path,
        body: {},
      });
      if (res.status < 300) {
        store.notify(successMessage, key === 'stop-agent' ? 'warn' : 'success');
      } else {
        store.notify('Perintah Game Watcher ditolak atau gagal.', 'error');
      }
      await pollStatus();
    } catch (err) {
      store.notify(`Gagal memanggil Game Watcher: ${String(err)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRelaunchAdmin() {
    setBusyAction('relaunch');
    try {
      await relaunchAsAdmin();
      store.notify('Meminta izin UAC Administrator untuk menjalankan ulang Control Center.', 'info');
    } catch (err) {
      store.notify(`Gagal relaunch sebagai Administrator: ${String(err)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Windows Privilege / Elevation */}
      <SectionCard
        title="Hak Akses Windows (Administrator)"
        description="Game dengan proteksi DirectInput (seperti Genshin Impact) memerlukan Control Center dan Game Watcher berjalan sebagai Administrator."
        action={
          <span
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-semibold ${
              isAdmin
                ? 'border-status-running/35 bg-status-running/8 text-status-running'
                : 'border-status-warn/35 bg-status-warn/8 text-status-warn'
            }`}
          >
            {isAdmin ? (
              <ShieldCheck size={14} strokeWidth={1.5} />
            ) : (
              <Shield size={14} strokeWidth={1.5} />
            )}
            <span>{isAdmin ? 'Mode Administrator Aktif' : 'Mode Pengguna Standar'}</span>
          </span>
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-2xl text-xs leading-relaxed text-muted">
            {isAdmin
              ? 'Mooie Control Center sudah berjalan dengan hak Administrator. Semua layanan anak yang dijalankan dari sini otomatis mewarisi hak akses yang sama.'
              : 'Saat ini aplikasi berjalan dalam mode Standar. Jika input otomatis ke game tidak merespons, jalankan ulang Control Center sebagai Administrator.'}
          </p>
          <button
            type="button"
            disabled={isAdmin || busyAction !== null}
            onClick={() => void handleRelaunchAdmin()}
            className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-45"
          >
            {busyAction === 'relaunch' ? (
              <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
            ) : (
              <ShieldCheck size={14} strokeWidth={1.5} />
            )}
            <span>{isAdmin ? 'Sudah Administrator' : 'Relaunch as Administrator'}</span>
          </button>
        </div>
      </SectionCard>

      {/* Instant Game Watcher Actions */}
      <SectionCard
        title="Kontrol Langsung Game Watcher (:8001)"
        description="Kendalikan pemantauan layar, tangkapan manual, dan agen auto-play Genshin secara real-time."
        action={
          <StatusLed
            tone={gwRunning ? 'running' : 'idle'}
            label={gwRunning ? 'Game Watcher Aktif' : 'Offline'}
          />
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex items-center justify-between rounded-md border border-hairline bg-canvas px-3.5 py-2.5 text-xs">
              <span className="text-muted">Monitor 2 Realtime</span>
              <StatusLed
                tone={voice?.realtime_monitor ? 'running' : 'idle'}
                label={voice?.realtime_monitor ? 'Aktif' : 'Nonaktif'}
              />
            </div>
            <div className="flex items-center justify-between rounded-md border border-hairline bg-canvas px-3.5 py-2.5 text-xs">
              <span className="text-muted">Genshin Auto-Play Agent</span>
              <StatusLed
                tone={voice?.genshin_auto_active ? 'warn' : 'idle'}
                label={voice?.genshin_auto_active ? 'Berjalan' : 'Siaga'}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-hairline pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!gwRunning || busyAction !== null}
                onClick={() =>
                  void runGwAction(
                    'capture',
                    '/api/manual_capture',
                    'Tangkapan layar manual dikirim ke Game Watcher.',
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Camera size={14} strokeWidth={1.5} />
                <span>Manual Capture</span>
              </button>

              <button
                type="button"
                disabled={!gwRunning || busyAction !== null}
                onClick={() =>
                  void runGwAction(
                    'realtime',
                    '/api/toggle_realtime',
                    'Mode pantau Monitor 2 Realtime dialihkan.',
                  )
                }
                className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${
                  voice?.realtime_monitor
                    ? 'border-status-running/40 bg-status-running/10 text-status-running'
                    : 'border-hairline bg-surface text-ink hover:border-strong hover:bg-subtle'
                }`}
              >
                <Monitor size={14} strokeWidth={1.5} />
                <span>Toggle Monitor 2</span>
              </button>

              <button
                type="button"
                disabled={!gwRunning || busyAction !== null}
                onClick={() =>
                  void runGwAction(
                    'agent',
                    '/api/toggle_game_agent',
                    'Status Auto-Play Genshin dialihkan.',
                  )
                }
                className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${
                  voice?.genshin_auto_active
                    ? 'border-status-warn/45 bg-status-warn/10 text-status-warn'
                    : 'border-hairline bg-surface text-ink hover:border-strong hover:bg-subtle'
                }`}
              >
                <Gamepad2 size={14} strokeWidth={1.5} />
                <span>Toggle Auto-Play Genshin</span>
              </button>
            </div>

            <button
              type="button"
              disabled={!gwRunning || busyAction !== null}
              onClick={() =>
                void runGwAction(
                  'stop-agent',
                  '/api/stop_game_agent',
                  'Emergency Stop terkirim: Game Agent dihentikan.',
                )
              }
              className="inline-flex items-center gap-1.5 rounded-md border border-status-danger bg-status-danger px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-status-danger/90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <OctagonAlert size={14} strokeWidth={1.5} />
              <span>Emergency Stop</span>
            </button>
          </div>
        </div>
      </SectionCard>

      {/* Capture Settings */}
      <SectionCard
        title="Konfigurasi Monitor & Kualitas Capture (.env)"
        description="Atur layar target dan resolusi frame yang dikirim ke model vision."
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            <Field
              label="Monitor Target"
              envKey="TARGET_MONITOR"
              htmlFor="env-target-mon"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'TARGET_MONITOR')}
              hint="Indeks monitor MSS (1 = utama, 2 = monitor kedua)."
            >
              <input
                id="env-target-mon"
                type="number"
                min={1}
                max={6}
                step={1}
                value={targetMonitor}
                onChange={(e) => store.setField('TARGET_MONITOR', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Lebar Capture (px)"
              envKey="CAPTURE_WIDTH"
              htmlFor="env-cap-w"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'CAPTURE_WIDTH')}
            >
              <input
                id="env-cap-w"
                type="number"
                min={320}
                max={3840}
                step={16}
                value={captureWidth}
                onChange={(e) => store.setField('CAPTURE_WIDTH', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Tinggi Capture (px)"
              envKey="CAPTURE_HEIGHT"
              htmlFor="env-cap-h"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'CAPTURE_HEIGHT')}
            >
              <input
                id="env-cap-h"
                type="number"
                min={240}
                max={2160}
                step={16}
                value={captureHeight}
                onChange={(e) => store.setField('CAPTURE_HEIGHT', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Kualitas JPEG (1-100)"
              envKey="CAPTURE_QUALITY"
              htmlFor="env-cap-q"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'CAPTURE_QUALITY')}
            >
              <input
                id="env-cap-q"
                type="number"
                min={20}
                max={100}
                step={5}
                value={captureQuality}
                onChange={(e) => store.setField('CAPTURE_QUALITY', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <Field
              label="Ambang Perbedaan Frame Statis"
              envKey="STATIC_DIFF_THRESHOLD"
              htmlFor="env-static-diff"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'STATIC_DIFF_THRESHOLD',
              )}
              hint="Batas minimal perubahan piksel agar layar tidak dianggap diam."
            >
              <input
                id="env-static-diff"
                type="number"
                step={0.1}
                min={0.1}
                max={50}
                value={staticDiff}
                onChange={(e) => store.setField('STATIC_DIFF_THRESHOLD', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Siklus Pemicu AFK"
              envKey="AFK_CYCLES_TRIGGER"
              htmlFor="env-afk-cycles"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'AFK_CYCLES_TRIGGER')}
              hint="Jumlah siklus layar statis sebelum Mooie menganggap pengguna sedang AFK."
            >
              <input
                id="env-afk-cycles"
                type="number"
                step={1}
                min={1}
                max={30}
                value={afkCycles}
                onChange={(e) => store.setField('AFK_CYCLES_TRIGGER', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <div className="border-t border-hairline pt-4">
            <ToggleSwitch
              id="env-gw-rt-speak"
              checked={realtimeSpeak}
              onChange={(next) =>
                store.setField('GAMEWATCHER_REALTIME_SPEAK', next ? 'true' : 'false')
              }
              label="Komentar Suara Otomatis Saat Pantau Layar (GAMEWATCHER_REALTIME_SPEAK)"
              description="Izinkan Mooie berkomentar langsung via TTS ketika perubahan signifikan terdeteksi di layar."
            />
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
