import { useCallback, useEffect, useState } from 'react';
import {
  FileBox,
  Loader2,
  MessageSquareText,
  MousePointerClick,
  RefreshCw,
  RotateCcw,
  Shirt,
  Sparkles,
} from 'lucide-react';
import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';
import { listVrmFiles, proxyMooieRequest } from '../../lib/tauriApi';

interface AvatarSleepPageProps {
  store: AppStore;
}

const POSE_PRESETS: Array<{
  id: string;
  label: string;
  duration: number;
  pose: Record<string, { x: number; y: number; z: number }>;
}> = [
  {
    id: 'wave',
    label: 'Sapa / Wave',
    duration: 3.0,
    pose: {
      head: { x: -0.05, y: 0.08, z: 0.1 },
      rightUpperArm: { x: 0.1, y: 0.2, z: -1.15 },
      rightLowerArm: { x: 0.0, y: 0.25, z: -0.65 },
    },
  },
  {
    id: 'think',
    label: 'Pose Berpikir',
    duration: 3.5,
    pose: {
      head: { x: 0.12, y: -0.14, z: 0.12 },
      neck: { x: 0.04, y: -0.05, z: 0.04 },
      rightUpperArm: { x: -0.45, y: 0.15, z: -0.55 },
      rightLowerArm: { x: -0.95, y: 0.0, z: -0.2 },
    },
  },
  {
    id: 'bow',
    label: 'Tunduk Sopan',
    duration: 2.5,
    pose: {
      spine: { x: 0.24, y: 0, z: 0 },
      head: { x: 0.18, y: 0, z: 0 },
    },
  },
  {
    id: 'reset',
    label: 'Reset Pose',
    duration: 0.6,
    pose: {
      head: { x: 0, y: 0, z: 0 },
      neck: { x: 0, y: 0, z: 0 },
      spine: { x: 0, y: 0, z: 0 },
      leftUpperArm: { x: 0, y: 0, z: 0 },
      rightUpperArm: { x: 0, y: 0, z: 0 },
      leftLowerArm: { x: 0, y: 0, z: 0 },
      rightLowerArm: { x: 0, y: 0, z: 0 },
    },
  },
];

export function AvatarSleepPage({ store }: AvatarSleepPageProps) {
  const [vrmFiles, setVrmFiles] = useState<string[]>([]);
  const [loadingVrm, setLoadingVrm] = useState(false);
  const [thoughtText, setThoughtText] = useState('');
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const serverRunning =
    store.services.find((s) => s.id === 'server')?.status === 'running';

  const sleepEnabled = parseBool(store.getValue('SLEEP_ENABLED'), true);
  const sleepStart = store.getValue('SLEEP_START');
  const sleepEnd = store.getValue('SLEEP_END');
  const sleepCooldown = store.getValue('SLEEP_REPLY_COOLDOWN_MINUTES');
  const sleepReturnIdle = store.getValue('SLEEP_RETURN_IDLE_MINUTES');

  const loadVrms = useCallback(async () => {
    setLoadingVrm(true);
    try {
      const files = await listVrmFiles();
      setVrmFiles(files);
    } catch (err) {
      store.notify(`Gagal memindai file .vrm: ${String(err)}`, 'error');
    } finally {
      setLoadingVrm(false);
    }
  }, [store]);

  useEffect(() => {
    void loadVrms();
  }, [loadVrms]);

  async function runPetAction(key: string, fn: () => Promise<void>) {
    setBusyAction(key);
    try {
      await fn();
    } catch (err) {
      store.notify(`Perintah Desktop Pet gagal: ${String(err)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSwitchOutfit(avatar: 'main' | 'hangout') {
    await runPetAction(`outfit-${avatar}`, async () => {
      const res = await proxyMooieRequest({
        target: 'server',
        method: 'POST',
        path: '/api/pet/avatar',
        body: { avatar },
      });
      if (res.status < 300) {
        store.notify(`Outfit avatar diganti ke ${avatar === 'main' ? 'Main' : 'Hangout'}.`, 'success');
      } else {
        store.notify('Gagal mengganti outfit. Pastikan Server (:8000) berjalan.', 'error');
      }
    });
  }

  async function handleThoughtTest() {
    await runPetAction('thought', async () => {
      const text = thoughtText.trim();
      const res = await proxyMooieRequest<{ text?: string }>({
        target: 'server',
        method: 'POST',
        path: '/api/pet/thought',
        body: text ? { text } : {},
      });
      if (res.status < 300) {
        store.notify(`Thought bubble terkirim: "${res.body?.text || text || 'otomatis'}"`, 'success');
      } else {
        store.notify('Gagal mengirim thought bubble.', 'error');
      }
    });
  }

  async function handlePose(preset: (typeof POSE_PRESETS)[number]) {
    await runPetAction(`pose-${preset.id}`, async () => {
      const res = await proxyMooieRequest({
        target: 'server',
        method: 'POST',
        path: '/api/pet/pose',
        body: { pose: preset.pose, duration: preset.duration },
      });
      if (res.status < 300) {
        store.notify(`Pose "${preset.label}" dikirim ke Desktop Pet.`, 'success');
      } else {
        store.notify('Gagal mengirim pose ke Desktop Pet.', 'error');
      }
    });
  }

  return (
    <div className="space-y-6">
      {/* Avatar & Outfit */}
      <SectionCard
        title="Avatar VRM & Outfit Desktop Pet"
        description="Ganti outfit VRM, kelola mode Click-Through, dan lihat berkas .vrm yang terdeteksi di folder proyek."
        action={
          <button
            type="button"
            onClick={() => void loadVrms()}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink hover:border-strong"
          >
            <RefreshCw
              size={13}
              strokeWidth={1.5}
              className={loadingVrm ? 'animate-spin' : ''}
            />
            <span>Pindai .vrm</span>
          </button>
        }
      >
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() => void handleSwitchOutfit('main')}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Shirt size={14} strokeWidth={1.5} />
              <span>Pakai Outfit Main</span>
            </button>
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() => void handleSwitchOutfit('hangout')}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3.5 py-1.5 text-xs font-semibold text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Shirt size={14} strokeWidth={1.5} />
              <span>Pakai Outfit Hangout</span>
            </button>
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() =>
                void runPetAction('clickthrough', async () => {
                  await proxyMooieRequest({
                    target: 'server',
                    method: 'POST',
                    path: '/api/pet/clickthrough',
                    body: { action: 'toggle' },
                  });
                  store.notify('Mode Click-Through Desktop Pet dialihkan.', 'info');
                })
              }
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-50"
            >
              <MousePointerClick size={14} strokeWidth={1.5} />
              <span>Toggle Click-Through</span>
            </button>
          </div>

          <div className="rounded-md border border-hairline bg-canvas p-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">
              File .vrm Terdeteksi di Root Proyek ({vrmFiles.length})
            </div>
            {vrmFiles.length === 0 ? (
              <p className="mt-2 text-xs text-muted">
                Tidak ditemukan file .vrm di direktori utama proyek.
              </p>
            ) : (
              <ul className="mt-2 flex flex-wrap gap-2">
                {vrmFiles.map((file) => (
                  <li
                    key={file}
                    className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-2.5 py-1 font-mono text-xs text-ink"
                  >
                    <FileBox size={13} strokeWidth={1.5} className="text-muted" />
                    <span>{file}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </SectionCard>

      {/* Thought Bubble & Pose Tester */}
      <SectionCard
        title="Uji Cepat Thought Bubble & Pose"
        description="Kirim teks balon pikiran atau uji manipulasi tulang VRM secara langsung ke Desktop Pet."
      >
        <div className="space-y-5">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Field
                label="Teks Thought Bubble (opsional)"
                htmlFor="thought-bubble-input"
                hint="Kosongkan untuk memicu pikiran bawah sadar otomatis dari server."
              >
                <input
                  id="thought-bubble-input"
                  type="text"
                  value={thoughtText}
                  onChange={(e) => setThoughtText(e.target.value)}
                  placeholder="Contoh: Lagi pengen minum teh hangat..."
                  className={INPUT_CLASS}
                />
              </Field>
            </div>
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() => void handleThoughtTest()}
              className="mb-5 inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3.5 text-xs font-semibold text-ink transition-colors duration-150 hover:border-strong disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busyAction === 'thought' ? (
                <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
              ) : (
                <MessageSquareText size={14} strokeWidth={1.5} />
              )}
              <span>Kirim Thought Bubble</span>
            </button>
          </div>

          <div className="border-t border-hairline pt-4">
            <div className="mb-2 text-xs font-semibold text-ink">Preset Pose 3D VRM</div>
            <div className="flex flex-wrap items-center gap-2">
              {POSE_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  disabled={!serverRunning || busyAction !== null}
                  onClick={() => void handlePose(preset)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {preset.id === 'reset' ? (
                    <RotateCcw size={14} strokeWidth={1.5} />
                  ) : (
                    <Sparkles size={14} strokeWidth={1.5} />
                  )}
                  <span>{preset.label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </SectionCard>

      {/* Sleep Schedule */}
      <SectionCard
        title="Jadwal Tidur Mooie (.env)"
        description="Berlaku untuk Game Watcher dan Desktop Pet; Web dan Discord tetap siaga."
      >
        <div className="space-y-5">
          <ToggleSwitch
            id="env-sleep-enabled"
            checked={sleepEnabled}
            onChange={(next) => store.setField('SLEEP_ENABLED', next ? 'true' : 'false')}
            label="Aktifkan Jadwal Tidur Otomatis (SLEEP_ENABLED)"
            description="Mooie otomatis masuk mode tidur sesuai jam mulai dan bangun di bawah ini."
          />

          <div className="grid grid-cols-1 gap-5 border-t border-hairline pt-4 sm:grid-cols-2">
            <Field
              label="Jam Mulai Tidur"
              envKey="SLEEP_START"
              htmlFor="env-sleep-start"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'SLEEP_START')}
              hint="Format 24 jam HH:MM (misal 23:59)."
            >
              <input
                id="env-sleep-start"
                type="time"
                value={sleepStart}
                onChange={(e) => store.setField('SLEEP_START', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Jam Bangun"
              envKey="SLEEP_END"
              htmlFor="env-sleep-end"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'SLEEP_END')}
              hint="Format 24 jam HH:MM (misal 04:30)."
            >
              <input
                id="env-sleep-end"
                type="time"
                value={sleepEnd}
                onChange={(e) => store.setField('SLEEP_END', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Cooldown Balasan Saat Tidur (menit)"
              envKey="SLEEP_REPLY_COOLDOWN_MINUTES"
              htmlFor="env-sleep-cooldown"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'SLEEP_REPLY_COOLDOWN_MINUTES',
              )}
              hint="Jika dipanggil saat tidur, Mooie menjawab mengantuk sekali lalu diam selama durasi ini."
            >
              <input
                id="env-sleep-cooldown"
                type="number"
                min={1}
                max={240}
                step={1}
                value={sleepCooldown}
                onChange={(e) => store.setField('SLEEP_REPLY_COOLDOWN_MINUTES', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Kembali Tidur Setelah Idle (menit)"
              envKey="SLEEP_RETURN_IDLE_MINUTES"
              htmlFor="env-sleep-return"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'SLEEP_RETURN_IDLE_MINUTES',
              )}
              hint="Setelah dibangunkan manual di jam tidur, Mooie kembali tidur jika hening selama durasi ini."
            >
              <input
                id="env-sleep-return"
                type="number"
                min={1}
                max={240}
                step={1}
                value={sleepReturnIdle}
                onChange={(e) => store.setField('SLEEP_RETURN_IDLE_MINUTES', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
