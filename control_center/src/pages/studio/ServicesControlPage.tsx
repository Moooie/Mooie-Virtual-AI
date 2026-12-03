import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Link2,
  Loader2,
  Mic,
  MicOff,
  Moon,
  MousePointerClick,
  OctagonAlert,
  Play,
  RotateCw,
  Shirt,
  Square,
  Sun,
  Terminal,
  Unlink2,
} from 'lucide-react';
import { SectionCard } from '../../components/ui/SectionCard';
import { INPUT_CLASS } from '../../components/ui/Field';
import { StatusLed, serviceStatusLabel } from '../../components/ui/StatusLed';
import type { AppStore } from '../../hooks/useAppStore';
import {
  SERVICE_DESCRIPTIONS,
  formatMemoryMb,
  formatUptime,
} from '../../lib/envMeta';
import { proxyMooieRequest } from '../../lib/tauriApi';
import type {
  PageId,
  PetStatusResponse,
  ServiceId,
  VoiceStatus,
  YouTubeStatus,
} from '../../types/mooie';

interface ServicesControlPageProps {
  store: AppStore;
  onNavigate: (page: PageId) => void;
}

const SERVICE_TO_CONSOLE_PAGE: Record<ServiceId, PageId> = {
  server: 'console-server',
  desktop_pet: 'console-desktop-pet',
  game_watcher: 'console-game-watcher',
  discord_bot: 'console-discord-bot',
};

export function ServicesControlPage({ store, onNavigate }: ServicesControlPageProps) {
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [yt, setYt] = useState<YouTubeStatus | null>(null);
  const [pet, setPet] = useState<PetStatusResponse | null>(null);
  const [ytInput, setYtInput] = useState<string>('');
  const [quickBusy, setQuickBusy] = useState<string | null>(null);
  const [activeAvatar, setActiveAvatar] = useState<'main' | 'hangout'>('main');

  const serverRunning = store.services.find((s) => s.id === 'server')?.status === 'running';
  const gwRunning = store.services.find((s) => s.id === 'game_watcher')?.status === 'running';

  // Seed YouTube input from saved config if empty
  useEffect(() => {
    const configured = store.getValue('YOUTUBE_LIVE_URL');
    if (configured && !ytInput) {
      setYtInput(configured);
    }
  }, [store, ytInput]);

  const pollQuickTelemetry = useCallback(async () => {
    const tasks: Array<Promise<void>> = [];

    if (gwRunning) {
      tasks.push(
        proxyMooieRequest<VoiceStatus>({
          target: 'game_watcher',
          method: 'GET',
          path: '/api/voice_status',
        })
          .then((res) => {
            if (res.status >= 200 && res.status < 300) setVoice(res.body);
          })
          .catch(() => setVoice(null)),
      );
      tasks.push(
        proxyMooieRequest<YouTubeStatus>({
          target: 'game_watcher',
          method: 'GET',
          path: '/api/youtube/status',
        })
          .then((res) => {
            if (res.status >= 200 && res.status < 300) setYt(res.body);
          })
          .catch(() => setYt(null)),
      );
    } else {
      setVoice(null);
      setYt(null);
    }

    if (serverRunning) {
      tasks.push(
        proxyMooieRequest<PetStatusResponse>({
          target: 'server',
          method: 'GET',
          path: '/api/pet/status',
        })
          .then((res) => {
            if (res.status >= 200 && res.status < 300) setPet(res.body);
          })
          .catch(() => setPet(null)),
      );
    } else {
      setPet(null);
    }

    await Promise.all(tasks);
  }, [gwRunning, serverRunning]);

  useEffect(() => {
    void pollQuickTelemetry();
    const timer = window.setInterval(() => {
      void pollQuickTelemetry();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [pollQuickTelemetry]);

  async function runQuickAction(key: string, fn: () => Promise<void>) {
    setQuickBusy(key);
    try {
      await fn();
      await pollQuickTelemetry();
    } catch (err) {
      store.notify(`Aksi cepat gagal: ${String(err)}`, 'error');
    } finally {
      setQuickBusy(null);
    }
  }

  async function handleYoutubeConnect() {
    const url = ytInput.trim();
    if (!url) {
      store.notify('Masukkan URL atau Video ID YouTube Live terlebih dahulu.', 'warn');
      return;
    }
    await runQuickAction('yt-connect', async () => {
      const res = await proxyMooieRequest<{ ok?: boolean; error?: string }>({
        target: 'game_watcher',
        method: 'POST',
        path: '/api/youtube/connect',
        body: { url },
      });
      if (res.status >= 400 || res.body?.ok === false) {
        store.notify(res.body?.error || 'Gagal menghubungkan YouTube Live.', 'error');
        return;
      }
      store.notify('YouTube Live Co-Host terhubung.', 'success');
    });
  }

  async function handleYoutubeDisconnect() {
    await runQuickAction('yt-disconnect', async () => {
      await proxyMooieRequest({
        target: 'game_watcher',
        method: 'POST',
        path: '/api/youtube/disconnect',
        body: {},
      });
      store.notify('Koneksi YouTube Live diputuskan.', 'info');
    });
  }

  async function handleSwitchAvatar(next: 'main' | 'hangout') {
    await runQuickAction(`avatar-${next}`, async () => {
      const res = await proxyMooieRequest({
        target: 'server',
        method: 'POST',
        path: '/api/pet/avatar',
        body: { avatar: next },
      });
      if (res.status >= 200 && res.status < 300) {
        setActiveAvatar(next);
        store.notify(
          `Outfit Desktop Pet diubah ke ${next === 'main' ? 'Main' : 'Hangout'}.`,
          'success',
        );
      } else {
        store.notify('Gagal mengganti outfit (pastikan Server aktif).', 'error');
      }
    });
  }

  async function handleKillswitch() {
    await runQuickAction('killswitch', async () => {
      const results = await Promise.allSettled([
        proxyMooieRequest({
          target: 'game_watcher',
          method: 'POST',
          path: '/api/stop_game_agent',
          body: {},
        }),
        proxyMooieRequest({
          target: 'game_watcher',
          method: 'POST',
          path: '/api/browser_abort',
          body: {},
        }),
        proxyMooieRequest({
          target: 'server',
          method: 'POST',
          path: '/api/browser_abort',
          body: {},
        }),
      ]);
      const anyOk = results.some((r) => r.status === 'fulfilled');
      store.notify(
        anyOk
          ? 'Killswitch Darurat aktif: Game Agent & Browser otomasi dihentikan.'
          : 'Tidak ada layanan aktif yang merespons killswitch.',
        anyOk ? 'warn' : 'error',
      );
    });
  }

  const totalMemoryMb = store.services.reduce((acc, s) => acc + (s.memory_mb || 0), 0);

  return (
    <div className="space-y-6">
      {/* Summary Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-hairline bg-surface px-4 py-3">
          <div className="text-xs font-medium text-muted">Layanan Berjalan</div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="font-mono text-xl font-semibold tabular-nums text-ink">
              {store.runningCount}/{store.services.length}
            </span>
            <span className="text-xs text-muted">aktif saat ini</span>
          </div>
        </div>
        <div className="rounded-lg border border-hairline bg-surface px-4 py-3">
          <div className="text-xs font-medium text-muted">Total Memori Proses</div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="font-mono text-xl font-semibold tabular-nums text-ink">
              {formatMemoryMb(totalMemoryMb)}
            </span>
            <span className="text-xs text-muted">gabungan 4 layanan</span>
          </div>
        </div>
        <div className="rounded-lg border border-hairline bg-surface px-4 py-3">
          <div className="text-xs font-medium text-muted">Klien Desktop Pet</div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="font-mono text-xl font-semibold tabular-nums text-ink">
              {pet ? pet.clients : '--'}
            </span>
            <span className="text-xs text-muted">
              {serverRunning ? 'terhubung ke :8000' : 'server belum aktif'}
            </span>
          </div>
        </div>
      </div>

      {/* 4 Service Control Cards */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold tracking-tight text-ink">
              Kontrol Layanan Mooie
            </h2>
            <p className="text-xs text-muted">
              Kelola seluruh proses backend dan avatar tanpa membuka jendela terminal terpisah.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('studio-telemetry')}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle"
          >
            <Activity size={14} strokeWidth={1.5} />
            <span>Buka Live Status</span>
          </button>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {store.services.map((svc) => {
            const busy = Boolean(store.busyServices[svc.id]) || store.batchBusy !== null;
            const isRunning = svc.status === 'running';
            const isActiveState =
              svc.status === 'running' ||
              svc.status === 'starting' ||
              svc.status === 'restarting';
            const errCount = store.errorCountByService[svc.id] ?? 0;

            return (
              <article
                key={svc.id}
                className="flex flex-col justify-between rounded-lg border border-hairline bg-surface p-4"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <StatusLed status={svc.status} />
                        <h3 className="truncate text-sm font-semibold text-ink">
                          {svc.label}
                        </h3>
                        {svc.port ? (
                          <span className="rounded bg-subtle px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-muted">
                            :{svc.port}
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-muted">
                        {SERVICE_DESCRIPTIONS[svc.id]}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                        svc.status === 'running'
                          ? 'border-status-running/30 bg-status-running/8 text-status-running'
                          : svc.status === 'crashed'
                            ? 'border-status-danger/30 bg-status-danger/8 text-status-danger'
                            : svc.status === 'starting' || svc.status === 'restarting'
                              ? 'border-status-warn/30 bg-status-warn/8 text-status-warn'
                              : 'border-hairline bg-subtle text-muted'
                      }`}
                    >
                      {serviceStatusLabel(svc.status)}
                    </span>
                  </div>

                  {/* Metrics Grid */}
                  <div className="mt-4 grid grid-cols-3 gap-2 rounded-md border border-hairline bg-canvas px-3 py-2">
                    <div>
                      <div className="text-[10px] font-medium uppercase tracking-wide text-muted">
                        PID
                      </div>
                      <div className="mt-0.5 font-mono text-xs font-medium tabular-nums text-ink">
                        {svc.pid ?? '--'}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] font-medium uppercase tracking-wide text-muted">
                        RAM
                      </div>
                      <div className="mt-0.5 font-mono text-xs font-medium tabular-nums text-ink">
                        {formatMemoryMb(svc.memory_mb)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] font-medium uppercase tracking-wide text-muted">
                        Uptime
                      </div>
                      <div className="mt-0.5 font-mono text-xs font-medium tabular-nums text-ink">
                        {formatUptime(svc.uptime_secs)}
                      </div>
                    </div>
                  </div>

                  {svc.status === 'crashed' && svc.last_exit_code !== null ? (
                    <div className="mt-2 rounded-md border border-status-danger/30 bg-status-danger/6 px-2.5 py-1 text-xs text-status-danger">
                      Proses keluar tidak normal (exit code{' '}
                      <span className="font-mono tabular-nums">{svc.last_exit_code}</span>).
                    </div>
                  ) : null}
                </div>

                {/* Controls */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3">
                  <div className="flex items-center gap-1.5">
                    {!isActiveState ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void store.handleStartService(svc.id)}
                        className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-55"
                      >
                        {busy ? (
                          <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                        ) : (
                          <Play size={14} strokeWidth={1.5} />
                        )}
                        <span>Start</span>
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void store.handleStopService(svc.id)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3 py-1.5 text-xs font-semibold text-ink transition-colors duration-150 hover:border-strong disabled:cursor-not-allowed disabled:opacity-55"
                      >
                        {busy ? (
                          <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                        ) : (
                          <Square size={14} strokeWidth={1.5} />
                        )}
                        <span>Stop</span>
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={busy || !isRunning}
                      onClick={() => void store.handleRestartService(svc.id)}
                      className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-2.5 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      <RotateCw size={14} strokeWidth={1.5} />
                      <span>Restart</span>
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => onNavigate(SERVICE_TO_CONSOLE_PAGE[svc.id])}
                    className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-muted transition-colors duration-150 hover:bg-subtle hover:text-ink"
                  >
                    <Terminal size={14} strokeWidth={1.5} />
                    <span>Log</span>
                    {errCount > 0 ? (
                      <span className="rounded bg-status-danger/12 px-1 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-status-danger">
                        {errCount}
                      </span>
                    ) : null}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Quick Controls Bar */}
      <SectionCard
        title="Quick Controls Bar"
        description="Aksi langsung studio untuk YouTube Live, outfit VRM, mode tidur, mikrofon, dan penghentian darurat."
        action={
          <StatusLed
            tone={gwRunning || serverRunning ? 'running' : 'idle'}
            label={gwRunning || serverRunning ? 'Bridge Tersedia' : 'Layanan Offline'}
          />
        }
      >
        <div className="space-y-4">
          {/* Quick YouTube Live bar */}
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="flex-1">
              <input
                type="text"
                value={ytInput}
                onChange={(e) => setYtInput(e.target.value)}
                placeholder="Tempel URL YouTube Live atau Video ID (contoh: https://youtube.com/watch?v=...)"
                className={INPUT_CLASS}
              />
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                disabled={!gwRunning || quickBusy !== null}
                onClick={() => void handleYoutubeConnect()}
                className="inline-flex h-[34px] items-center gap-1.5 rounded-md bg-accent-primary px-3 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
              >
                {quickBusy === 'yt-connect' ? (
                  <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                ) : (
                  <Link2 size={14} strokeWidth={1.5} />
                )}
                <span>{yt?.running ? 'Reconnect YT' : 'Connect YT'}</span>
              </button>
              <button
                type="button"
                disabled={!gwRunning || !yt?.running || quickBusy !== null}
                onClick={() => void handleYoutubeDisconnect()}
                className="inline-flex h-[34px] items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Unlink2 size={14} strokeWidth={1.5} />
                <span>Disconnect</span>
              </button>
            </div>
          </div>

          {/* Instant Action Buttons Row */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline pt-4">
            <div className="flex flex-wrap items-center gap-2">
              {/* Outfit Switcher */}
              <div className="inline-flex rounded-md border border-hairline bg-subtle p-0.5">
                <button
                  type="button"
                  disabled={!serverRunning || quickBusy !== null}
                  onClick={() => void handleSwitchAvatar('main')}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors duration-150 disabled:opacity-45 ${
                    activeAvatar === 'main'
                      ? 'bg-surface text-ink border border-hairline'
                      : 'text-muted hover:text-ink border border-transparent'
                  }`}
                >
                  <Shirt size={14} strokeWidth={1.5} />
                  <span>Outfit Main</span>
                </button>
                <button
                  type="button"
                  disabled={!serverRunning || quickBusy !== null}
                  onClick={() => void handleSwitchAvatar('hangout')}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors duration-150 disabled:opacity-45 ${
                    activeAvatar === 'hangout'
                      ? 'bg-surface text-ink border border-hairline'
                      : 'text-muted hover:text-ink border border-transparent'
                  }`}
                >
                  <span>Hangout</span>
                </button>
              </div>

              {/* Sleep / Wake */}
              <button
                type="button"
                disabled={!gwRunning || quickBusy !== null}
                onClick={() =>
                  void runQuickAction('sleep', async () => {
                    await proxyMooieRequest({
                      target: 'game_watcher',
                      method: 'POST',
                      path: '/api/toggle_sleep',
                      body: {},
                    });
                    store.notify('Status Tidur/Bangun Mooie dialihkan.', 'info');
                  })
                }
                className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${
                  voice?.sleeping
                    ? 'border-status-warn/40 bg-status-warn/10 text-status-warn'
                    : 'border-hairline bg-surface text-ink hover:border-strong hover:bg-subtle'
                }`}
              >
                {voice?.sleeping ? (
                  <Sun size={15} strokeWidth={1.5} />
                ) : (
                  <Moon size={15} strokeWidth={1.5} />
                )}
                <span>{voice?.sleeping ? 'Bangunkan Mooie' : 'Mode Tidur'}</span>
              </button>

              {/* Click-Through */}
              <button
                type="button"
                disabled={!serverRunning || quickBusy !== null}
                onClick={() =>
                  void runQuickAction('clickthrough', async () => {
                    await proxyMooieRequest({
                      target: 'server',
                      method: 'POST',
                      path: '/api/pet/clickthrough',
                      body: { action: 'toggle' },
                    });
                    store.notify('Mode Click-Through Desktop Pet dialihkan.', 'info');
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
              >
                <MousePointerClick size={15} strokeWidth={1.5} />
                <span>Click-Through</span>
              </button>

              {/* Mute Mic */}
              <button
                type="button"
                disabled={!gwRunning || quickBusy !== null}
                onClick={() =>
                  void runQuickAction('mute', async () => {
                    await proxyMooieRequest({
                      target: 'game_watcher',
                      method: 'POST',
                      path: '/api/toggle_voice',
                      body: {},
                    });
                    store.notify('Status mikrofon dialihkan.', 'info');
                  })
                }
                className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${
                  voice?.mic_muted
                    ? 'border-status-danger/40 bg-status-danger/10 text-status-danger'
                    : 'border-hairline bg-surface text-ink hover:border-strong hover:bg-subtle'
                }`}
              >
                {voice?.mic_muted ? (
                  <MicOff size={15} strokeWidth={1.5} />
                ) : (
                  <Mic size={15} strokeWidth={1.5} />
                )}
                <span>{voice?.mic_muted ? 'Unmute Mic' : 'Mute Mic'}</span>
              </button>
            </div>

            {/* Emergency Red Killswitch */}
            <button
              type="button"
              disabled={(!gwRunning && !serverRunning) || quickBusy !== null}
              onClick={() => void handleKillswitch()}
              className="inline-flex items-center gap-1.5 rounded-md border border-status-danger bg-status-danger px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-status-danger/90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {quickBusy === 'killswitch' ? (
                <Loader2 size={15} strokeWidth={1.5} className="animate-spin" />
              ) : (
                <OctagonAlert size={15} strokeWidth={1.5} />
              )}
              <span>Killswitch Darurat (Game & Browser)</span>
            </button>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
