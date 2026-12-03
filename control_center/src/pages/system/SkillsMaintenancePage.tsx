import { useCallback, useEffect, useState } from 'react';
import {
  Archive,
  FolderCode,
  Globe,
  Loader2,
  OctagonAlert,
  RefreshCw,
  RotateCcw,
} from 'lucide-react';
import { Field, INPUT_CLASS, SELECT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';
import { proxyMooieRequest } from '../../lib/tauriApi';
import type {
  BrowserStatusResponse,
  CodingProject,
  CodingProjectsResponse,
  SkillListItem,
  SkillsListResponse,
} from '../../types/mooie';

interface SkillsMaintenancePageProps {
  store: AppStore;
}

export function SkillsMaintenancePage({ store }: SkillsMaintenancePageProps) {
  const [browserStatus, setBrowserStatus] = useState<BrowserStatusResponse | null>(null);
  const [skills, setSkills] = useState<SkillListItem[]>([]);
  const [projects, setProjects] = useState<CodingProject[]>([]);
  const [loadingInfo, setLoadingInfo] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const serverRunning =
    store.services.find((s) => s.id === 'server')?.status === 'running';

  const pianoEnabled = parseBool(store.getValue('PIANO_ENABLED'), false);
  const pianoUrl = store.getValue('PIANO_URL');
  const pianoBpm = store.getValue('PIANO_BPM');

  const browserEngine = store.getValue('BROWSER_ENGINE') || 'auto';
  const browserHeadless = parseBool(store.getValue('BROWSER_HEADLESS'), false);
  const browserEphemeral = parseBool(store.getValue('BROWSER_EPHEMERAL'), true);
  const browserKillswitch = store.getValue('BROWSER_KILLSWITCH_KEY');

  const backupEnabled = parseBool(store.getValue('WEEKLY_BACKUP_ENABLED'), true);
  const backupInterval = store.getValue('BACKUP_INTERVAL_DAYS');
  const backupMaxKeep = store.getValue('BACKUP_MAX_KEEP');
  const backupDest = store.getValue('BACKUP_DEST_DIR');
  const autoDeleteDays = store.getValue('AUTO_DELETE_DAYS');

  const fetchMaintenanceData = useCallback(async () => {
    if (!serverRunning) {
      setBrowserStatus(null);
      setSkills([]);
      setProjects([]);
      return;
    }
    setLoadingInfo(true);
    try {
      const [bRes, sRes, cRes] = await Promise.allSettled([
        proxyMooieRequest<BrowserStatusResponse>({
          target: 'server',
          method: 'GET',
          path: '/api/browser/status',
        }),
        proxyMooieRequest<SkillsListResponse>({
          target: 'server',
          method: 'GET',
          path: '/api/skills/list',
        }),
        proxyMooieRequest<CodingProjectsResponse>({
          target: 'server',
          method: 'GET',
          path: '/api/coding/projects',
        }),
      ]);

      if (bRes.status === 'fulfilled' && bRes.value.status < 300) {
        setBrowserStatus(bRes.value.body);
      }
      if (sRes.status === 'fulfilled' && sRes.value.status < 300) {
        setSkills(sRes.value.body?.skills ?? []);
      }
      if (cRes.status === 'fulfilled' && cRes.value.status < 300) {
        setProjects(cRes.value.body?.result?.data?.projects ?? []);
      }
    } finally {
      setLoadingInfo(false);
    }
  }, [serverRunning]);

  useEffect(() => {
    void fetchMaintenanceData();
  }, [fetchMaintenanceData]);

  async function handleBrowserAction(path: string, label: string) {
    setBusyAction(path);
    try {
      const res = await proxyMooieRequest<{ message?: string; result?: { message?: string } }>({
        target: 'server',
        method: 'POST',
        path,
        body: {},
      });
      if (res.status < 300) {
        const msg = res.body?.result?.message || res.body?.message || `${label} berhasil.`;
        store.notify(msg, path.includes('abort') ? 'warn' : 'success');
      } else {
        store.notify(`${label} gagal dijalankan.`, 'error');
      }
      await fetchMaintenanceData();
    } catch (err) {
      store.notify(`${label} gagal: ${String(err)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleBackupNow() {
    setBusyAction('backup');
    try {
      const res = await proxyMooieRequest<{
        status?: string;
        message?: string;
        result?: { success?: boolean; message?: string };
      }>({
        target: 'server',
        method: 'POST',
        path: '/api/skills/execute',
        body: { skill: 'backup', params: { force: true } },
      });
      if (res.status < 300 && res.body?.result?.success !== false) {
        store.notify(
          res.body?.result?.message || 'Backup proyek selesai dibuat.',
          'success',
        );
      } else {
        store.notify(
          res.body?.result?.message || res.body?.message || 'Gagal menjalankan backup.',
          'error',
        );
      }
    } catch (err) {
      store.notify(`Backup gagal: ${String(err)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Piano Virtual */}
      <SectionCard
        title="Piano Virtual"
        description="Konfigurasi skill bermain piano virtual otomatis di browser."
      >
        <div className="space-y-5">
          <ToggleSwitch
            id="env-piano-enabled"
            checked={pianoEnabled}
            onChange={(next) => store.setField('PIANO_ENABLED', next ? 'true' : 'false')}
            label="Aktifkan Skill Piano Virtual (PIANO_ENABLED)"
            description="Mengizinkan Mooie mengeksekusi aransemen nada ke halaman piano virtual."
          />

          <div className="grid grid-cols-1 gap-5 border-t border-hairline pt-4 md:grid-cols-3">
            <Field
              label="URL Piano Virtual"
              envKey="PIANO_URL"
              htmlFor="env-piano-url"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'PIANO_URL')}
              className="md:col-span-2"
            >
              <input
                id="env-piano-url"
                type="url"
                value={pianoUrl}
                onChange={(e) => store.setField('PIANO_URL', e.target.value)}
                className={INPUT_CLASS}
              />
            </Field>

            <Field
              label="Tempo Default (BPM)"
              envKey="PIANO_BPM"
              htmlFor="env-piano-bpm"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'PIANO_BPM')}
            >
              <input
                id="env-piano-bpm"
                type="number"
                min={40}
                max={240}
                step={5}
                value={pianoBpm}
                onChange={(e) => store.setField('PIANO_BPM', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>

      {/* Browser Playwright */}
      <SectionCard
        title="Browser Otomasi (Playwright)"
        description="Kelola mesin browser, mode privasi, serta tombol reset/abort sesi browser aktif."
        action={
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() => void handleBrowserAction('/api/browser/reset', 'Reset Browser')}
              className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:border-strong hover:bg-subtle disabled:opacity-45"
            >
              <RotateCcw size={13} strokeWidth={1.5} />
              <span>Reset Browser</span>
            </button>
            <button
              type="button"
              disabled={!serverRunning || busyAction !== null}
              onClick={() => void handleBrowserAction('/api/browser_abort', 'Abort Browser')}
              className="inline-flex items-center gap-1.5 rounded-md border border-status-danger bg-status-danger px-2.5 py-1 text-xs font-semibold text-surface hover:bg-status-danger/90 disabled:opacity-45"
            >
              <OctagonAlert size={13} strokeWidth={1.5} />
              <span>Abort Browser</span>
            </button>
          </div>
        }
      >
        <div className="space-y-5">
          <div className="flex items-center justify-between rounded-md border border-hairline bg-canvas px-3.5 py-2.5 text-xs">
            <span className="flex items-center gap-2 text-muted">
              <Globe size={14} strokeWidth={1.5} />
              <span>
                {browserStatus?.result?.message ||
                  (serverRunning ? 'Status browser siap dimuat.' : 'Server (:8000) belum berjalan.')}
              </span>
            </span>
            <StatusLed tone={serverRunning ? 'running' : 'idle'} />
          </div>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field
              label="Mesin Browser"
              envKey="BROWSER_ENGINE"
              htmlFor="env-browser-engine"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'BROWSER_ENGINE')}
            >
              <select
                id="env-browser-engine"
                value={browserEngine}
                onChange={(e) => store.setField('BROWSER_ENGINE', e.target.value)}
                className={SELECT_CLASS}
              >
                <option value="auto">Auto (Deteksi otomatis)</option>
                <option value="chromium">Chromium (Playwright)</option>
                <option value="brave">Brave Browser</option>
              </select>
            </Field>

            <Field
              label="Pintasan Killswitch Browser"
              envKey="BROWSER_KILLSWITCH_KEY"
              htmlFor="env-browser-ks"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'BROWSER_KILLSWITCH_KEY',
              )}
            >
              <input
                id="env-browser-ks"
                type="text"
                value={browserKillswitch}
                onChange={(e) => store.setField('BROWSER_KILLSWITCH_KEY', e.target.value)}
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
            </Field>
          </div>

          <div className="space-y-4 border-t border-hairline pt-4">
            <ToggleSwitch
              id="env-browser-headless"
              checked={browserHeadless}
              onChange={(next) =>
                store.setField('BROWSER_HEADLESS', next ? 'true' : 'false')
              }
              label="Mode Headless (BROWSER_HEADLESS)"
              description="Jalankan browser di latar belakang tanpa membuka jendela visual."
            />
            <ToggleSwitch
              id="env-browser-ephemeral"
              checked={browserEphemeral}
              onChange={(next) =>
                store.setField('BROWSER_EPHEMERAL', next ? 'true' : 'false')
              }
              label="Sesi Ephemeral / Sementara (BROWSER_EPHEMERAL)"
              description="Bersihkan cookie dan data sesi browser setiap kali selesai."
            />
          </div>
        </div>
      </SectionCard>

      {/* Weekly Backup & DB Retention */}
      <SectionCard
        title="Backup Mingguan & Retensi Database"
        description="Pencadangan proyek terenkripsi DPAPI serta pembersihan berkala riwayat chat lama."
        action={
          <button
            type="button"
            disabled={!serverRunning || busyAction !== null}
            onClick={() => void handleBackupNow()}
            className="inline-flex items-center gap-1.5 rounded-md bg-accent-primary px-3 py-1.5 text-xs font-semibold text-surface transition-colors duration-150 hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === 'backup' ? (
              <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
            ) : (
              <Archive size={14} strokeWidth={1.5} />
            )}
            <span>Backup Sekarang</span>
          </button>
        }
      >
        <div className="space-y-5">
          <ToggleSwitch
            id="env-backup-enabled"
            checked={backupEnabled}
            onChange={(next) =>
              store.setField('WEEKLY_BACKUP_ENABLED', next ? 'true' : 'false')
            }
            label="Aktifkan Backup Mingguan Otomatis (WEEKLY_BACKUP_ENABLED)"
            description="Mencadangkan kode, database SQLite, dan .env terenkripsi secara berkala."
          />

          <div className="grid grid-cols-1 gap-5 border-t border-hairline pt-4 sm:grid-cols-3">
            <Field
              label="Interval Backup (hari)"
              envKey="BACKUP_INTERVAL_DAYS"
              htmlFor="env-backup-int"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'BACKUP_INTERVAL_DAYS')}
            >
              <input
                id="env-backup-int"
                type="number"
                min={1}
                max={90}
                step={1}
                value={backupInterval}
                onChange={(e) => store.setField('BACKUP_INTERVAL_DAYS', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Maksimum Arsip Disimpan"
              envKey="BACKUP_MAX_KEEP"
              htmlFor="env-backup-keep"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'BACKUP_MAX_KEEP')}
            >
              <input
                id="env-backup-keep"
                type="number"
                min={1}
                max={50}
                step={1}
                value={backupMaxKeep}
                onChange={(e) => store.setField('BACKUP_MAX_KEEP', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Retensi Database (hari)"
              envKey="AUTO_DELETE_DAYS"
              htmlFor="env-auto-del"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'AUTO_DELETE_DAYS')}
              hint="Usia riwayat pesan sebelum dibersihkan otomatis."
            >
              <input
                id="env-auto-del"
                type="number"
                min={1}
                max={365}
                step={1}
                value={autoDeleteDays}
                onChange={(e) => store.setField('AUTO_DELETE_DAYS', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <Field
            label="Folder Tujuan Backup"
            envKey="BACKUP_DEST_DIR"
            htmlFor="env-backup-dest"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'BACKUP_DEST_DIR')}
          >
            <input
              id="env-backup-dest"
              type="text"
              value={backupDest}
              onChange={(e) => store.setField('BACKUP_DEST_DIR', e.target.value)}
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
          </Field>
        </div>
      </SectionCard>

      {/* Skills Registry & Coding Agent Projects */}
      <SectionCard
        title="Daftar Skills Aktif & Proyek Coding Agent"
        description="Diambil langsung dari Server (:8000) melalui /api/skills/list dan /api/coding/projects."
        action={
          <button
            type="button"
            disabled={!serverRunning || loadingInfo}
            onClick={() => void fetchMaintenanceData()}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink hover:border-strong disabled:opacity-45"
          >
            <RefreshCw
              size={13}
              strokeWidth={1.5}
              className={loadingInfo ? 'animate-spin' : ''}
            />
            <span>Muat Ulang</span>
          </button>
        }
      >
        {!serverRunning ? (
          <p className="text-xs text-muted">
            Nyalakan Server (:8000) untuk melihat daftar skill aktif dan proyek Coding Agent.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Active Skills */}
            <div className="rounded-md border border-hairline bg-canvas p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-muted">
                Skills Terdaftar ({skills.length})
              </div>
              {skills.length === 0 ? (
                <p className="mt-2.5 text-xs text-muted">Tidak ada skill yang dilaporkan.</p>
              ) : (
                <ul className="mt-2.5 divide-y divide-hairline">
                  {skills.map((skill) => (
                    <li
                      key={skill.name}
                      className="flex items-start justify-between gap-2 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-ink">{skill.name}</div>
                        {skill.description ? (
                          <div className="mt-0.5 text-[11px] text-muted">
                            {skill.description}
                          </div>
                        ) : null}
                      </div>
                      <StatusLed
                        tone={skill.enabled === false ? 'idle' : 'running'}
                        label={skill.enabled === false ? 'Nonaktif' : 'Aktif'}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Coding Projects */}
            <div className="rounded-md border border-hairline bg-canvas p-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
                <FolderCode size={14} strokeWidth={1.5} />
                <span>Proyek Coding Agent ({projects.length})</span>
              </div>
              {projects.length === 0 ? (
                <p className="mt-2.5 text-xs text-muted">
                  Belum ada proyek di workspace Coding Agent.
                </p>
              ) : (
                <ul className="mt-2.5 divide-y divide-hairline">
                  {projects.map((proj) => (
                    <li
                      key={proj.name}
                      className="flex items-center justify-between gap-2 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-mono font-semibold text-ink">
                          {proj.name}
                        </div>
                        <div className="truncate font-mono text-[11px] text-muted">
                          {proj.path}
                        </div>
                      </div>
                      <span className="shrink-0 rounded bg-subtle px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-ink">
                        {proj.language}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
