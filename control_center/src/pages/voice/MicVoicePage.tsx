import { useCallback, useEffect, useState } from 'react';
import { Mic, MicOff, RefreshCw } from 'lucide-react';
import { Field, INPUT_CLASS, SELECT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { StatusLed } from '../../components/ui/StatusLed';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';
import { proxyMooieRequest } from '../../lib/tauriApi';
import type { AudioDevice, AudioDevicesResponse, VoiceStatus } from '../../types/mooie';

interface MicVoicePageProps {
  store: AppStore;
}

export function MicVoicePage({ store }: MicVoicePageProps) {
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [devices, setDevices] = useState<AudioDevice[]>([]);
  const [loadingDevices, setLoadingDevices] = useState(false);
  const [togglingMute, setTogglingMute] = useState(false);

  const gwRunning =
    store.services.find((s) => s.id === 'game_watcher')?.status === 'running';

  const audioDevice = store.getValue('AUDIO_INPUT_DEVICE');
  const voiceMode = store.getValue('VOICE_MODE') || 'turn_based';
  const micMode = store.getValue('MIC_MODE') || 'continuous';
  const fanFilter = parseBool(store.getValue('MIC_FAN_FILTER'), true);
  const autoGain = parseBool(store.getValue('MIC_AUTO_GAIN'), true);
  const duplexPrefetch = parseBool(store.getValue('VOICE_DUPLEX_PREFETCH'), true);
  const duplexRatio = store.getValue('VOICE_DUPLEX_ENERGY_RATIO');
  const duplexMaxFalse = store.getValue('VOICE_DUPLEX_MAX_FALSE_BARGEINS');
  const ttsSpeed = store.getValue('TTS_SPEED') || '1.0';

  const pollVoice = useCallback(async () => {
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

  const fetchDevices = useCallback(async () => {
    if (!gwRunning) {
      setDevices([]);
      return;
    }
    setLoadingDevices(true);
    try {
      const res = await proxyMooieRequest<AudioDevicesResponse>({
        target: 'game_watcher',
        method: 'GET',
        path: '/api/audio/devices',
      });
      if (res.status < 300 && Array.isArray(res.body?.devices)) {
        setDevices(res.body.devices);
      }
    } catch {
      setDevices([]);
    } finally {
      setLoadingDevices(false);
    }
  }, [gwRunning]);

  useEffect(() => {
    void fetchDevices();
  }, [fetchDevices]);

  useEffect(() => {
    void pollVoice();
    const timer = window.setInterval(() => {
      void pollVoice();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [pollVoice]);

  async function handleToggleMute() {
    setTogglingMute(true);
    try {
      await proxyMooieRequest({
        target: 'game_watcher',
        method: 'POST',
        path: '/api/toggle_voice',
        body: {},
      });
      await pollVoice();
    } catch (err) {
      store.notify(`Gagal mengubah status mute mic: ${String(err)}`, 'error');
    } finally {
      setTogglingMute(false);
    }
  }

  const statePills = [
    { label: 'Listening', active: Boolean(voice?.listening), tone: 'running' as const },
    { label: 'Speaking', active: Boolean(voice?.speaking), tone: 'running' as const },
    { label: 'Processing', active: Boolean(voice?.processing), tone: 'warn' as const },
    { label: 'Muted', active: Boolean(voice?.mic_muted), tone: 'danger' as const },
    { label: 'Sleeping', active: Boolean(voice?.sleeping), tone: 'warn' as const },
  ];

  const ttsNumeric = Number.parseFloat(ttsSpeed);
  const ttsSliderVal = Number.isFinite(ttsNumeric) ? ttsNumeric : 1.0;

  return (
    <div className="space-y-6">
      {/* Live Voice Indicator */}
      <SectionCard
        title="Indikator Suara Langsung"
        description="Status pipeline mikrofon dan suara dari Game Watcher (:8001), diperbarui tiap 2 detik."
        action={
          <button
            type="button"
            disabled={!gwRunning || togglingMute}
            onClick={() => void handleToggleMute()}
            className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-semibold transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${
              voice?.mic_muted
                ? 'border-status-danger/45 bg-status-danger/10 text-status-danger'
                : 'border-hairline bg-surface text-ink hover:border-strong hover:bg-subtle'
            }`}
          >
            {voice?.mic_muted ? (
              <MicOff size={14} strokeWidth={1.5} />
            ) : (
              <Mic size={14} strokeWidth={1.5} />
            )}
            <span>{voice?.mic_muted ? 'Unmute Mic' : 'Mute Mic'}</span>
          </button>
        }
      >
        <div className="flex flex-wrap items-center gap-2.5">
          {statePills.map((pill) => (
            <div
              key={pill.label}
              className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs ${
                pill.active
                  ? 'border-strong bg-surface font-semibold text-ink'
                  : 'border-hairline bg-canvas text-muted'
              }`}
            >
              <StatusLed tone={pill.active ? pill.tone : 'idle'} />
              <span>{pill.label}</span>
            </div>
          ))}
          {!gwRunning ? (
            <span className="text-xs text-muted">
              Nyalakan Game Watcher (:8001) untuk memantau status suara secara live.
            </span>
          ) : null}
        </div>
      </SectionCard>

      {/* Windows Audio Input Device */}
      <SectionCard
        title="Perangkat Mikrofon Windows"
        description="Pilih perangkat input audio asli dari Windows melalui endpoint /api/audio/devices."
        action={
          <button
            type="button"
            disabled={!gwRunning || loadingDevices}
            onClick={() => void fetchDevices()}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink hover:border-strong disabled:opacity-50"
          >
            <RefreshCw
              size={13}
              strokeWidth={1.5}
              className={loadingDevices ? 'animate-spin' : ''}
            />
            <span>Muat Ulang Perangkat</span>
          </button>
        }
      >
        <div className="space-y-4">
          <Field
            label="Mikrofon Input Aktif"
            envKey="AUDIO_INPUT_DEVICE"
            htmlFor="env-audio-device"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'AUDIO_INPUT_DEVICE')}
            hint={
              devices.length > 0
                ? `${devices.length} perangkat input terdeteksi dari Windows SoundDevice.`
                : 'Nyalakan Game Watcher untuk memuat dropdown perangkat Windows, atau isi indeks/nama manual.'
            }
          >
            {devices.length > 0 ? (
              <select
                id="env-audio-device"
                value={audioDevice}
                onChange={(e) => store.setField('AUDIO_INPUT_DEVICE', e.target.value)}
                className={SELECT_CLASS}
              >
                <option value="">Default Sistem Windows (Otomatis)</option>
                {devices.map((dev) => (
                  <option key={dev.index} value={String(dev.index)}>
                    [{dev.index}] {dev.name} ({dev.channels} ch)
                    {dev.is_default ? ' — Default' : ''}
                  </option>
                ))}
              </select>
            ) : (
              <input
                id="env-audio-device"
                type="text"
                value={audioDevice}
                onChange={(e) => store.setField('AUDIO_INPUT_DEVICE', e.target.value)}
                placeholder="Kosongkan untuk default sistem, atau masukkan indeks perangkat"
                className={INPUT_CLASS}
              />
            )}
          </Field>
        </div>
      </SectionCard>

      {/* Voice Mode, Mic Processing & TTS Speed */}
      <SectionCard
        title="Mode Interaksi Suara & Kecepatan TTS"
        description="Pengaturan mode giliran bicara, filter derau kipas, dan kecepatan suara Fish Audio."
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field
              label="Mode Percakapan Suara"
              envKey="VOICE_MODE"
              htmlFor="env-voice-mode"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'VOICE_MODE')}
              hint="Turn-based aman dipakai tanpa headphone; Duplex mengizinkan potong pembicaraan (barge-in)."
            >
              <select
                id="env-voice-mode"
                value={voiceMode}
                onChange={(e) => store.setField('VOICE_MODE', e.target.value)}
                className={SELECT_CLASS}
              >
                <option value="turn_based">Turn-Based (Aman tanpa headphone)</option>
                <option value="duplex">Full-Duplex (Barge-In dengan headphone)</option>
              </select>
            </Field>

            <Field
              label="Mode Aktivasi Mikrofon"
              envKey="MIC_MODE"
              htmlFor="env-mic-mode"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'MIC_MODE')}
              hint="Continuous mendeteksi suara otomatis via VAD; PTT menunggu tombol tahan."
            >
              <select
                id="env-mic-mode"
                value={micMode}
                onChange={(e) => store.setField('MIC_MODE', e.target.value)}
                className={SELECT_CLASS}
              >
                <option value="continuous">Continuous (Hands-Free VAD)</option>
                <option value="ptt">Push-to-Talk (PTT)</option>
              </select>
            </Field>
          </div>

          <div className="space-y-4 border-t border-hairline pt-4">
            <ToggleSwitch
              id="env-mic-fan"
              checked={fanFilter}
              onChange={(next) => store.setField('MIC_FAN_FILTER', next ? 'true' : 'false')}
              label="Filter Derau Kipas (MIC_FAN_FILTER)"
              description="Meredam gemuruh kipas frekuensi rendah sebelum deteksi suara."
            />
            <ToggleSwitch
              id="env-mic-agc"
              checked={autoGain}
              onChange={(next) => store.setField('MIC_AUTO_GAIN', next ? 'true' : 'false')}
              label="Auto Gain Control (MIC_AUTO_GAIN)"
              description="Menyeimbangkan volume suara masuk secara otomatis."
            />
            <ToggleSwitch
              id="env-duplex-prefetch"
              checked={duplexPrefetch}
              onChange={(next) =>
                store.setField('VOICE_DUPLEX_PREFETCH', next ? 'true' : 'false')
              }
              label="Prefetch Chunk Duplex (VOICE_DUPLEX_PREFETCH)"
              description="Mempercepat jeda antar kalimat TTS saat mode suara berjalan."
            />
          </div>

          <div className="grid grid-cols-1 gap-5 border-t border-hairline pt-4 md:grid-cols-3">
            <Field
              label={`Kecepatan Suara TTS (${ttsSliderVal.toFixed(2)}x)`}
              envKey="TTS_SPEED"
              htmlFor="env-tts-speed"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'TTS_SPEED')}
              hint="Standar 1.00x (rentang 0.70x - 1.40x)."
            >
              <div className="flex items-center gap-3 pt-1">
                <input
                  id="env-tts-speed"
                  type="range"
                  min={0.7}
                  max={1.4}
                  step={0.05}
                  value={ttsSliderVal}
                  onChange={(e) => store.setField('TTS_SPEED', e.target.value)}
                  className="w-full accent-[#C84B31]"
                />
                <span className="w-12 shrink-0 text-right font-mono text-xs tabular-nums text-ink">
                  {ttsSliderVal.toFixed(2)}x
                </span>
              </div>
            </Field>

            <Field
              label="Duplex Energy Ratio"
              envKey="VOICE_DUPLEX_ENERGY_RATIO"
              htmlFor="env-duplex-ratio"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'VOICE_DUPLEX_ENERGY_RATIO',
              )}
              hint="Ambang rasio energi untuk memicu barge-in."
            >
              <input
                id="env-duplex-ratio"
                type="number"
                step={0.1}
                min={1}
                max={10}
                value={duplexRatio}
                onChange={(e) => store.setField('VOICE_DUPLEX_ENERGY_RATIO', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Batas False Barge-In"
              envKey="VOICE_DUPLEX_MAX_FALSE_BARGEINS"
              htmlFor="env-duplex-false"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'VOICE_DUPLEX_MAX_FALSE_BARGEINS',
              )}
              hint="Jumlah pemicu palsu sebelum sistem menurunkan sensitivitas."
            >
              <input
                id="env-duplex-false"
                type="number"
                step={1}
                min={1}
                max={20}
                value={duplexMaxFalse}
                onChange={(e) =>
                  store.setField('VOICE_DUPLEX_MAX_FALSE_BARGEINS', e.target.value)
                }
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
