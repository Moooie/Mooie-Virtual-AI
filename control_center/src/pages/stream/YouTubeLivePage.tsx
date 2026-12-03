import { useCallback, useEffect, useState } from 'react';
import { Link2, Loader2, Radio, Unlink2 } from 'lucide-react';
import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';
import { proxyMooieRequest } from '../../lib/tauriApi';
import type { YouTubeStatus } from '../../types/mooie';

interface YouTubeLivePageProps {
  store: AppStore;
}

export function YouTubeLivePage({ store }: YouTubeLivePageProps) {
  const [status, setStatus] = useState<YouTubeStatus | null>(null);
  const [liveUrl, setLiveUrl] = useState<string>('');
  const [busy, setBusy] = useState<'connect' | 'disconnect' | null>(null);

  const gwRunning =
    store.services.find((s) => s.id === 'game_watcher')?.status === 'running';

  const savedUrl = store.getValue('YOUTUBE_LIVE_URL');
  const chatEnabled = parseBool(store.getValue('YOUTUBE_CHAT_ENABLED'), false);
  const chatInterval = store.getValue('YOUTUBE_CHAT_INTERVAL');
  const onlyMention = parseBool(store.getValue('YOUTUBE_CHAT_ONLY_MENTION'), false);

  useEffect(() => {
    if (savedUrl && !liveUrl) {
      setLiveUrl(savedUrl);
    }
  }, [savedUrl, liveUrl]);

  const pollStatus = useCallback(async () => {
    if (!gwRunning) {
      setStatus(null);
      return;
    }
    try {
      const res = await proxyMooieRequest<YouTubeStatus>({
        target: 'game_watcher',
        method: 'GET',
        path: '/api/youtube/status',
      });
      if (res.status >= 200 && res.status < 300) {
        setStatus(res.body);
      }
    } catch {
      setStatus(null);
    }
  }, [gwRunning]);

  useEffect(() => {
    void pollStatus();
    const timer = window.setInterval(() => {
      void pollStatus();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [pollStatus]);

  async function handleConnect() {
    const url = liveUrl.trim();
    if (!url) {
      store.notify('Masukkan URL livestream atau Video ID YouTube.', 'warn');
      return;
    }
    setBusy('connect');
    try {
      const parsedInterval = Number.parseFloat(chatInterval);
      const res = await proxyMooieRequest<YouTubeStatus & { ok?: boolean; error?: string }>({
        target: 'game_watcher',
        method: 'POST',
        path: '/api/youtube/connect',
        body: {
          url,
          interval: Number.isFinite(parsedInterval) && parsedInterval > 0 ? parsedInterval : undefined,
          only_mention: onlyMention,
        },
      });
      if (res.status >= 400 || res.body?.ok === false) {
        store.notify(res.body?.error || 'Gagal menghubungkan ke YouTube Live.', 'error');
      } else {
        setStatus(res.body);
        store.setField('YOUTUBE_LIVE_URL', url);
        store.notify('Terhubung ke live chat YouTube tanpa restart.', 'success');
      }
    } catch (err) {
      store.notify(`Koneksi YouTube Live gagal: ${String(err)}`, 'error');
    } finally {
      setBusy(null);
    }
  }

  async function handleDisconnect() {
    setBusy('disconnect');
    try {
      const res = await proxyMooieRequest<YouTubeStatus>({
        target: 'game_watcher',
        method: 'POST',
        path: '/api/youtube/disconnect',
        body: {},
      });
      if (res.status < 300) {
        setStatus(res.body);
      }
      store.notify('Pembaca live chat YouTube dihentikan.', 'info');
    } catch (err) {
      store.notify(`Gagal memutus YouTube Live: ${String(err)}`, 'error');
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Instant Runtime Connection */}
      <SectionCard
        title="Koneksi Instan YouTube Live"
        description="Hubungkan atau ganti siaran YouTube secara langsung tanpa me-restart Game Watcher."
        action={
          <StatusLed
            tone={status?.running ? 'running' : gwRunning ? 'idle' : 'warn'}
            label={
              status?.running
                ? 'Live Connected'
                : gwRunning
                  ? 'Siaga'
                  : 'Game Watcher Offline'
            }
          />
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-md border border-hairline bg-canvas px-3.5 py-2.5">
              <div className="text-[11px] text-muted">Status Pembaca Chat</div>
              <div className="mt-1 flex items-center gap-2 text-sm font-semibold text-ink">
                <Radio
                  size={15}
                  strokeWidth={1.5}
                  className={status?.running ? 'text-status-running' : 'text-muted'}
                />
                <span>{status?.running ? 'Aktif Membaca' : 'Tidak Terhubung'}</span>
              </div>
            </div>
            <div className="rounded-md border border-hairline bg-canvas px-3.5 py-2.5">
              <div className="text-[11px] text-muted">Video ID Aktif</div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                {status?.video_id || '--'}
              </div>
            </div>
            <div className="rounded-md border border-hairline bg-canvas px-3.5 py-2.5">
              <div className="text-[11px] text-muted">Antrean Komentar</div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                {status ? status.queue_size : '--'}
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Field
                label="URL Livestream atau Video ID"
                htmlFor="yt-live-instant-url"
                hint="Mendukung tautan youtube.com/watch?v=..., youtu.be/..., youtube.com/live/..., atau 11 karakter Video ID."
              >
                <input
                  id="yt-live-instant-url"
                  type="text"
                  value={liveUrl}
                  onChange={(e) => setLiveUrl(e.target.value)}
                  placeholder="https://www.youtube.com/watch?v=..."
                  className={INPUT_CLASS}
                />
              </Field>
            </div>
            <div className="flex shrink-0 items-center gap-2 pb-5">
              <button
                type="button"
                disabled={!gwRunning || busy !== null}
                onClick={() => void handleConnect()}
                className="inline-flex h-[34px] items-center gap-1.5 rounded-md bg-accent-primary px-3.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
              >
                {busy === 'connect' ? (
                  <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                ) : (
                  <Link2 size={14} strokeWidth={1.5} />
                )}
                <span>{status?.running ? 'Reconnect' : 'Connect'}</span>
              </button>
              <button
                type="button"
                disabled={!gwRunning || !status?.running || busy !== null}
                onClick={() => void handleDisconnect()}
                className="inline-flex h-[34px] items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
              >
                {busy === 'disconnect' ? (
                  <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                ) : (
                  <Unlink2 size={14} strokeWidth={1.5} />
                )}
                <span>Disconnect</span>
              </button>
            </div>
          </div>
        </div>
      </SectionCard>

      {/* Persistent .env YouTube settings */}
      <SectionCard
        title="Konfigurasi Default Co-Host (.env)"
        description="Nilai ini disimpan ke file .env dan langsung diterapkan lewat hot-reload saat Anda klik Simpan Perubahan."
      >
        <div className="space-y-5">
          <Field
            label="URL Default YouTube Live"
            envKey="YOUTUBE_LIVE_URL"
            htmlFor="env-yt-url"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'YOUTUBE_LIVE_URL')}
            hint="URL yang otomatis dipakai bila YOUTUBE_CHAT_ENABLED aktif saat Game Watcher menyala."
          >
            <input
              id="env-yt-url"
              type="text"
              value={savedUrl}
              onChange={(e) => store.setField('YOUTUBE_LIVE_URL', e.target.value)}
              placeholder="Kosongkan bila hanya ingin connect manual"
              className={INPUT_CLASS}
            />
          </Field>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field
              label="Interval Pembacaan Komentar (detik)"
              envKey="YOUTUBE_CHAT_INTERVAL"
              htmlFor="env-yt-interval"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'YOUTUBE_CHAT_INTERVAL')}
              hint="Jeda minimal antar respons Mooie ke live chat agar tidak mengganggu percakapan utama."
            >
              <input
                id="env-yt-interval"
                type="number"
                min={5}
                max={300}
                step={1}
                value={chatInterval}
                onChange={(e) => store.setField('YOUTUBE_CHAT_INTERVAL', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <div className="space-y-4 border-t border-hairline pt-4">
            <ToggleSwitch
              id="env-yt-enabled"
              checked={chatEnabled}
              onChange={(next) =>
                store.setField('YOUTUBE_CHAT_ENABLED', next ? 'true' : 'false')
              }
              label="Aktifkan YouTube Chat Saat Start (YOUTUBE_CHAT_ENABLED)"
              description="Jika aktif dan URL tersedia, pembaca live chat otomatis menyala saat Game Watcher dijalankan."
            />

            <ToggleSwitch
              id="env-yt-mention"
              checked={onlyMention}
              onChange={(next) =>
                store.setField('YOUTUBE_CHAT_ONLY_MENTION', next ? 'true' : 'false')
              }
              label="Hanya Balas Saat Nama Mooie Disebut (YOUTUBE_CHAT_ONLY_MENTION)"
              description="Membatasi respons co-host hanya pada komentar penonton yang menyebut Mooie."
            />
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
