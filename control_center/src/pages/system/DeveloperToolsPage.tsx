import { useState } from 'react';
import { FolderRoot, Hammer, Loader2, Terminal } from 'lucide-react';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { rebuildDesktopPet } from '../../lib/tauriApi';
import type { DevWatcherConfig, PetRuntime } from '../../types/mooie';

interface DeveloperToolsPageProps {
  store: AppStore;
  onOpenBuildLogs: () => void;
}

export function DeveloperToolsPage({ store, onOpenBuildLogs }: DeveloperToolsPageProps) {
  const [rebuilding, setRebuilding] = useState(false);

  const watcher = store.systemFlags.dev_watcher;
  const petRuntime = store.systemFlags.pet_runtime;
  const autoStartOnLaunch = store.systemFlags.auto_start_on_launch;

  function updateWatcher(patch: Partial<DevWatcherConfig>) {
    void store.handleUpdateDevWatcher({ ...watcher, ...patch });
  }

  function updateRuntime(next: PetRuntime) {
    if (next === petRuntime) return;
    void store.handleUpdatePetRuntime(next);
  }

  async function handleRebuildPet() {
    setRebuilding(true);
    try {
      await rebuildDesktopPet();
      store.notify(
        'Proses build Desktop Pet Tauri dimulai. Pantau progresnya di Live Console.',
        'info',
      );
      onOpenBuildLogs();
    } catch (err) {
      store.notify(`Gagal memulai rebuild Desktop Pet: ${String(err)}`, 'error');
    } finally {
      setRebuilding(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* App Launch Auto-Start */}
      <SectionCard
        title="Peluncuran Aplikasi (Mooie AI.exe)"
        description="Atur perilaku otomatis saat aplikasi utama Mooie AI.exe dibuka."
        action={
          <StatusLed
            tone={autoStartOnLaunch ? 'running' : 'idle'}
            label={autoStartOnLaunch ? 'Auto-Start Aktif' : 'Mode Siaga'}
          />
        }
      >
        <ToggleSwitch
          id="auto-start-on-launch"
          checked={autoStartOnLaunch}
          onChange={(enabled) => void store.handleUpdateAutoStartOnLaunch(enabled)}
          label="Otomatis nyalakan semua layanan saat Mooie AI.exe dibuka"
          description="Jika dimatikan, Control Center akan terbuka dalam mode siaga tanpa menyalakan 4 layanan (Server, Desktop Pet, Game Watcher, Discord Bot) secara otomatis."
        />
      </SectionCard>

      {/* Auto-Reload .py Watcher */}
      <SectionCard
        title="Developer Auto-Reload (File .py)"
        description="Otomatis me-restart layanan yang relevan saat berkas Python berubah (debounce 1.2 detik)."
        action={
          <StatusLed
            tone={watcher.enabled ? 'running' : 'idle'}
            label={watcher.enabled ? 'Watcher Aktif' : 'Nonaktif'}
          />
        }
      >
        <div className="space-y-5">
          <ToggleSwitch
            id="dev-watcher-master"
            checked={watcher.enabled}
            onChange={(enabled) => updateWatcher({ enabled })}
            label="Aktifkan Auto-Reload Saat File .py Berubah"
            description="Mengabaikan .venv, __pycache__, database, storage, tests, .git, dan control_center."
          />

          <div className="grid grid-cols-1 gap-3 border-t border-hairline pt-4 sm:grid-cols-3">
            {(
              [
                {
                  key: 'server',
                  title: 'Server (:8000)',
                  desc: 'Pantau server.py, modules/, dan skills/.',
                },
                {
                  key: 'game_watcher',
                  title: 'Game Watcher (:8001)',
                  desc: 'Pantau game_watcher/ dan modules/.',
                },
                {
                  key: 'discord_bot',
                  title: 'Discord Bot',
                  desc: 'Pantau discord_bot.py.',
                },
              ] as const
            ).map((item) => (
              <label
                key={item.key}
                className={`flex cursor-pointer items-start gap-2.5 rounded-md border p-3 transition-colors duration-150 ${
                  watcher[item.key]
                    ? 'border-strong bg-canvas'
                    : 'border-hairline bg-surface hover:bg-canvas/60'
                } ${!watcher.enabled ? 'opacity-60' : ''}`}
              >
                <input
                  type="checkbox"
                  checked={watcher[item.key]}
                  disabled={!watcher.enabled}
                  onChange={(e) => updateWatcher({ [item.key]: e.target.checked })}
                  className="mt-0.5 h-4 w-4 rounded accent-[#C84B31]"
                />
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-ink">{item.title}</div>
                  <div className="mt-0.5 text-[11px] leading-relaxed text-muted">
                    {item.desc}
                  </div>
                </div>
              </label>
            ))}
          </div>
        </div>
      </SectionCard>

      {/* Desktop Pet Runtime Selector */}
      <SectionCard
        title="Runtime Desktop Pet"
        description="Pilih mesin jendela yang digunakan saat menyalakan layanan Desktop Pet."
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => updateRuntime('tauri')}
            className={`flex flex-col items-start rounded-md border p-4 text-left transition-colors duration-150 ${
              petRuntime === 'tauri'
                ? 'border-accent-primary bg-canvas'
                : 'border-hairline bg-surface hover:border-strong'
            }`}
          >
            <div className="flex w-full items-center justify-between">
              <span className="text-sm font-semibold text-ink">Tauri v2 (Rekomendasi)</span>
              <StatusLed tone={petRuntime === 'tauri' ? 'running' : 'idle'} />
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              Binary native ringan berbasis WebView2 dengan konsumsi RAM rendah untuk avatar VRM.
            </p>
          </button>

          <button
            type="button"
            onClick={() => updateRuntime('electron')}
            className={`flex flex-col items-start rounded-md border p-4 text-left transition-colors duration-150 ${
              petRuntime === 'electron'
                ? 'border-accent-primary bg-canvas'
                : 'border-hairline bg-surface hover:border-strong'
            }`}
          >
            <div className="flex w-full items-center justify-between">
              <span className="text-sm font-semibold text-ink">Electron Fallback</span>
              <StatusLed tone={petRuntime === 'electron' ? 'running' : 'idle'} />
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              Menjalankan desktop_pet.py dengan argumen --electron sebagai cadangan kompatibilitas.
            </p>
          </button>
        </div>
      </SectionCard>

      {/* Rebuild Desktop Pet Tauri */}
      <SectionCard
        title="Rebuild Binary Desktop Pet Tauri"
        description="Menjalankan desktop_pet\\build_tauri.bat dengan cache Drive D dan mengalirkan seluruh log ke Live Console."
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-xl text-xs leading-relaxed text-muted">
            Gunakan tombol ini setelah mengubah kode frontend atau Rust di folder{' '}
            <code className="font-mono">desktop_pet/</code>. Control Center tetap berjalan stabil selama proses kompilasi berlangsung.
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenBuildLogs}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-subtle"
            >
              <Terminal size={14} strokeWidth={1.5} />
              <span>Buka Log Build</span>
            </button>
            <button
              type="button"
              disabled={rebuilding}
              onClick={() => void handleRebuildPet()}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3.5 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-55"
            >
              {rebuilding ? (
                <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
              ) : (
                <Hammer size={14} strokeWidth={1.5} />
              )}
              <span>Rebuild Desktop Pet Tauri</span>
            </button>
          </div>
        </div>
      </SectionCard>

      {/* Workspace Root Info */}
      <SectionCard
        title="Informasi Workspace"
        description="Direktori root proyek Mooie yang dikelola oleh Control Center."
      >
        <div className="flex items-center gap-2.5 rounded-md border border-hairline bg-canvas px-3.5 py-2.5 font-mono text-xs text-ink">
          <FolderRoot size={15} strokeWidth={1.5} className="shrink-0 text-muted" />
          <span className="truncate">{store.systemFlags.workspace_root}</span>
        </div>
      </SectionCard>
    </div>
  );
}
