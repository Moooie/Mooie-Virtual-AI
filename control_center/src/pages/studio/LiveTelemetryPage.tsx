import { useCallback, useEffect, useState } from 'react';
import { BookOpen, Heart, RefreshCw, Sparkles } from 'lucide-react';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import type { AppStore } from '../../hooks/useAppStore';
import { proxyMooieRequest } from '../../lib/tauriApi';
import type {
  CompanionOverview,
  PetStatusResponse,
  ServerHealthResponse,
  VoiceStatus,
} from '../../types/mooie';

interface LiveTelemetryPageProps {
  store: AppStore;
}

export function LiveTelemetryPage({ store }: LiveTelemetryPageProps) {
  const [health, setHealth] = useState<ServerHealthResponse | null>(null);
  const [pet, setPet] = useState<PetStatusResponse | null>(null);
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [overview, setOverview] = useState<CompanionOverview | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string>('--');
  const [refreshing, setRefreshing] = useState(false);

  const serverRunning = store.services.find((s) => s.id === 'server')?.status === 'running';
  const gwRunning = store.services.find((s) => s.id === 'game_watcher')?.status === 'running';

  const fetchAll = useCallback(async () => {
    setRefreshing(true);
    try {
      const jobs: Array<Promise<void>> = [];

      if (serverRunning) {
        jobs.push(
          proxyMooieRequest<ServerHealthResponse>({
            target: 'server',
            method: 'GET',
            path: '/api/health',
          })
            .then((r) => setHealth(r.status < 300 ? r.body : null))
            .catch(() => setHealth(null)),
        );
        jobs.push(
          proxyMooieRequest<PetStatusResponse>({
            target: 'server',
            method: 'GET',
            path: '/api/pet/status',
          })
            .then((r) => setPet(r.status < 300 ? r.body : null))
            .catch(() => setPet(null)),
        );
        jobs.push(
          proxyMooieRequest<CompanionOverview>({
            target: 'server',
            method: 'GET',
            path: '/api/companion/overview',
          })
            .then((r) => setOverview(r.status < 300 ? r.body : null))
            .catch(() => setOverview(null)),
        );
      } else {
        setHealth(null);
        setPet(null);
        setOverview(null);
      }

      if (gwRunning) {
        jobs.push(
          proxyMooieRequest<VoiceStatus>({
            target: 'game_watcher',
            method: 'GET',
            path: '/api/voice_status',
          })
            .then((r) => setVoice(r.status < 300 ? r.body : null))
            .catch(() => setVoice(null)),
        );
      } else {
        setVoice(null);
      }

      await Promise.all(jobs);
      const now = new Date();
      setLastUpdated(
        `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`,
      );
    } finally {
      setRefreshing(false);
    }
  }, [gwRunning, serverRunning]);

  useEffect(() => {
    void fetchAll();
    const timer = window.setInterval(() => {
      void fetchAll();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [fetchAll]);

  const voiceBadges = [
    { key: 'listening', label: 'Listening', active: Boolean(voice?.listening), tone: 'running' as const },
    { key: 'speaking', label: 'Speaking', active: Boolean(voice?.speaking), tone: 'running' as const },
    { key: 'processing', label: 'Processing', active: Boolean(voice?.processing), tone: 'warn' as const },
    { key: 'mic_muted', label: 'Mic Muted', active: Boolean(voice?.mic_muted), tone: 'danger' as const },
    { key: 'sleeping', label: 'Mode Tidur', active: Boolean(voice?.sleeping), tone: 'warn' as const },
    { key: 'realtime_monitor', label: 'Monitor 2 Realtime', active: Boolean(voice?.realtime_monitor), tone: 'running' as const },
    { key: 'genshin_auto_active', label: 'Genshin Auto', active: Boolean(voice?.genshin_auto_active), tone: 'warn' as const },
    { key: 'youtube_connected', label: 'YouTube Live', active: Boolean(voice?.youtube_connected), tone: 'running' as const },
  ];

  const affection = overview?.affection;
  const topics = overview?.topics ?? [];
  const journals = overview?.journals ?? [];

  return (
    <div className="space-y-6">
      {/* Live Runtime Telemetry */}
      <SectionCard
        title="Telemetry Runtime Langsung"
        description="Diperbarui otomatis setiap 2 detik saat halaman ini terbuka."
        action={
          <div className="flex items-center gap-2.5">
            <span className="font-mono text-xs tabular-nums text-muted">
              Update: {lastUpdated}
            </span>
            <button
              type="button"
              onClick={() => void fetchAll()}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong"
            >
              <RefreshCw
                size={13}
                strokeWidth={1.5}
                className={refreshing ? 'animate-spin' : ''}
              />
              <span>Muat Ulang</span>
            </button>
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {/* Server & Pet */}
          <div className="rounded-md border border-hairline bg-canvas p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                Server (:8000) & Desktop Pet
              </span>
              <StatusLed
                tone={health?.status === 'ok' ? 'running' : 'idle'}
                label={health?.status === 'ok' ? 'Terhubung' : 'Offline'}
              />
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-3 text-xs">
              <div>
                <dt className="text-muted">Aplikasi</dt>
                <dd className="mt-0.5 font-medium text-ink">{health?.app ?? '--'}</dd>
              </div>
              <div>
                <dt className="text-muted">Port HTTP</dt>
                <dd className="mt-0.5 font-mono tabular-nums text-ink">
                  {health?.port ?? '--'}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Klien Desktop Pet</dt>
                <dd className="mt-0.5 font-mono tabular-nums text-ink">
                  {pet ? pet.clients : health?.pet_clients ?? '--'}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Status Bicara Pet</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {pet ? (pet.is_speaking ? 'Sedang Berbicara' : 'Siaga') : '--'}
                </dd>
              </div>
            </dl>
          </div>

          {/* Game Watcher Voice & Mode State */}
          <div className="rounded-md border border-hairline bg-canvas p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                Status Suara & Watcher (:8001)
              </span>
              <StatusLed
                tone={voice ? 'running' : 'idle'}
                label={voice ? 'Terhubung' : 'Offline'}
              />
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {voiceBadges.map((item) => (
                <div
                  key={item.key}
                  className={`flex items-center justify-between rounded-md border px-2.5 py-1.5 text-xs ${
                    item.active
                      ? 'border-strong bg-surface text-ink font-medium'
                      : 'border-hairline bg-subtle/60 text-muted'
                  }`}
                >
                  <span>{item.label}</span>
                  <StatusLed tone={item.active ? item.tone : 'idle'} />
                </div>
              ))}
            </div>
          </div>
        </div>
      </SectionCard>

      {/* Companion Memory & Affection */}
      <SectionCard
        title="Memori & Kedekatan Mooie"
        description="Ringkasan hubungan, topik favorit, dan catatan jurnal 7 hari terakhir dari /api/companion/overview."
      >
        {!overview ? (
          <div className="rounded-md border border-hairline bg-canvas px-4 py-6 text-center text-xs text-muted">
            Nyalakan layanan <span className="font-semibold text-ink">Server (:8000)</span> untuk membaca ringkasan memori dan jurnal Mooie.
          </div>
        ) : (
          <div className="space-y-5">
            {/* Affection KPI row */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-md border border-hairline bg-canvas px-3.5 py-3">
                <div className="flex items-center gap-1.5 text-xs text-muted">
                  <Heart size={14} strokeWidth={1.5} className="text-accent-primary" />
                  <span>Level Kedekatan</span>
                </div>
                <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-ink">
                  Lv. {affection?.affection_level ?? 1}
                </div>
              </div>
              <div className="rounded-md border border-hairline bg-canvas px-3.5 py-3">
                <div className="text-xs text-muted">Skor Kedekatan</div>
                <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-ink">
                  {typeof affection?.affection_score === 'number'
                    ? affection.affection_score.toFixed(1)
                    : '--'}
                </div>
              </div>
              <div className="rounded-md border border-hairline bg-canvas px-3.5 py-3">
                <div className="text-xs text-muted">Total Interaksi</div>
                <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-ink">
                  {affection?.interaction_count ?? 0}
                </div>
              </div>
              <div className="rounded-md border border-hairline bg-canvas px-3.5 py-3">
                <div className="text-xs text-muted">Hari Bersama</div>
                <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-ink">
                  {affection?.days_known ?? '--'}
                </div>
              </div>
            </div>

            {/* Topics & Journals 2-col */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded-md border border-hairline bg-canvas p-4">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted">
                  <Sparkles size={14} strokeWidth={1.5} />
                  <span>Topik Favorit</span>
                </div>
                {topics.length === 0 ? (
                  <p className="mt-3 text-xs text-muted">Belum ada preferensi topik yang tercatat.</p>
                ) : (
                  <ul className="mt-3 divide-y divide-hairline">
                    {topics.map((topic, idx) => (
                      <li
                        key={`${topic.item ?? 'topic'}-${idx}`}
                        className="flex items-center justify-between gap-3 py-2 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium text-ink">
                            {topic.item ?? 'Topik'}
                          </div>
                          <div className="text-[11px] text-muted">
                            {topic.category ?? 'umum'}
                            {topic.opinion ? ` — ${topic.opinion}` : ''}
                          </div>
                        </div>
                        <div className="shrink-0 text-right font-mono tabular-nums text-muted">
                          {typeof topic.interaction_count === 'number'
                            ? `${topic.interaction_count}x`
                            : '--'}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-md border border-hairline bg-canvas p-4">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted">
                  <BookOpen size={14} strokeWidth={1.5} />
                  <span>Jurnal 7 Hari Terakhir</span>
                </div>
                {journals.length === 0 ? (
                  <p className="mt-3 text-xs text-muted">Belum ada entri jurnal dalam 7 hari terakhir.</p>
                ) : (
                  <ul className="mt-3 space-y-2.5">
                    {journals.map((entry, idx) => (
                      <li
                        key={`${entry.entry_date ?? entry.date ?? idx}-${idx}`}
                        className="rounded-md border border-hairline bg-surface p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-medium tabular-nums text-ink">
                            {entry.entry_date ?? entry.date ?? 'Tanggal'}
                          </span>
                          {entry.mood ? (
                            <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] font-medium text-muted">
                              {entry.mood}
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1.5 leading-relaxed text-muted">
                          {entry.summary || '(Tidak ada ringkasan)'}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
