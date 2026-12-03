import { RotateCcw } from 'lucide-react';
import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import type { AppStore } from '../../hooks/useAppStore';
import { VAD_STT_DEFAULTS } from '../../lib/envMeta';

interface VadTuningPageProps {
  store: AppStore;
}

interface NumericSpec {
  key: string;
  label: string;
  hint: string;
  step: string;
}

const VAD_PRIMARY_FIELDS: NumericSpec[] = [
  {
    key: 'VAD_SILENCE_TIMEOUT',
    label: 'Timeout Hening (detik)',
    hint: 'Durasi jeda setelah berhenti bicara sebelum rekaman dikirim.',
    step: '0.1',
  },
  {
    key: 'VAD_NOISE_RATIO',
    label: 'Rasio Derau (Noise Ratio)',
    hint: 'Pengali energi suara di atas noise floor ruangan.',
    step: '0.1',
  },
  {
    key: 'VAD_ENERGY_THRESHOLD',
    label: 'Ambang Energi Dasar',
    hint: 'Batas energi RMS minimum untuk memicu deteksi suara.',
    step: '0.0005',
  },
  {
    key: 'VAD_HARMONY_MIN',
    label: 'Minimum Rasio Pita Suara',
    hint: 'Rasio energi pita 200-3800 Hz agar chunk dianggap suara manusia.',
    step: '0.02',
  },
  {
    key: 'VAD_THRESHOLD_MAX',
    label: 'Batas Atas Ambang Adaptif',
    hint: 'Mencegah ambang adaptif naik terlalu tinggi di ruangan bising.',
    step: '0.005',
  },
  {
    key: 'VAD_VOICE_GAP_TIMEOUT',
    label: 'Timeout Jeda Tanpa Suara Manusia (detik)',
    hint: 'Batalkan capture bila terlalu lama hanya menangkap derau kipas.',
    step: '0.2',
  },
];

const VAD_ADVANCED_FIELDS: NumericSpec[] = [
  {
    key: 'VAD_MAX_SPEECH_TIMEOUT',
    label: 'Maksimum Durasi Bicara (detik)',
    hint: 'Batas panjang satu segmen suara sebelum dipotong otomatis.',
    step: '5',
  },
  {
    key: 'VAD_BAND_RATIO',
    label: 'VAD Band Ratio',
    hint: 'Rasio energi pita ucapan standar.',
    step: '0.02',
  },
  {
    key: 'VAD_SPECTRAL_BAND',
    label: 'Spectral Band',
    hint: 'Ambang spektral pemisah derau latar.',
    step: '0.02',
  },
  {
    key: 'VAD_SPECTRAL_FLOOR_RATIO',
    label: 'Spectral Floor Ratio',
    hint: 'Rasio lantai spektral adaptif.',
    step: '0.1',
  },
  {
    key: 'VAD_SEGMENT_BAND_MIN',
    label: 'Segment Band Minimum',
    hint: 'Ambang minimum pita vokal untuk seluruh segmen.',
    step: '0.02',
  },
  {
    key: 'VAD_MIN_VOICED_RATIO',
    label: 'Min Voiced Ratio Segmen',
    hint: 'Proporsi minimal chunk berpita suara agar segmen dikirim ke STT.',
    step: '0.02',
  },
];

const STT_NUMERIC_FIELDS: NumericSpec[] = [
  {
    key: 'STT_HIGHPASS_HZ',
    label: 'Filter High-Pass (Hz)',
    hint: 'Memotong gemuruh kipas di bawah frekuensi ini (default 200 Hz).',
    step: '10',
  },
  {
    key: 'STT_NOISE_GATE_BAND',
    label: 'Noise Gate Band',
    hint: 'Chunk di bawah pita ini dibisukan sebelum dikirim ke Whisper.',
    step: '0.01',
  },
  {
    key: 'STT_MIN_AUDIO_SECONDS',
    label: 'Durasi Audio Minimal (detik)',
    hint: 'Rekaman lebih pendek dari ini diabaikan.',
    step: '0.1',
  },
  {
    key: 'STT_MIN_VOICED_RATIO',
    label: 'Min Voiced Ratio STT',
    hint: 'Proporsi suara manusia minimum pada tahap pra-Whisper.',
    step: '0.01',
  },
  {
    key: 'STT_NO_SPEECH_MAX',
    label: 'Batas No-Speech Probability',
    hint: 'Tolak transkrip Whisper jika probabilitas tanpa ucapan melebihi batas.',
    step: '0.05',
  },
  {
    key: 'STT_HALLUCINATION_MAX_SECONDS',
    label: 'Durasi Maks Cek Halusinasi (detik)',
    hint: 'Segmen di bawah durasi ini diperiksa lebih ketat terhadap blocklist.',
    step: '0.5',
  },
];

export function VadTuningPage({ store }: VadTuningPageProps) {
  function handleResetDefaults() {
    store.setFields(VAD_STT_DEFAULTS);
    store.notify(
      'Seluruh parameter VAD & Whisper dimuat ke nilai default. Klik Simpan Perubahan untuk menerapkan.',
      'info',
    );
  }

  return (
    <div className="space-y-6">
      {/* Primary VAD */}
      <SectionCard
        title="Kalibrasi Ambang VAD (Voice Activity Detection)"
        description="Sesuaikan sensitivitas mikrofon dan gerbang anti-derau kipas sesuai akustik ruangan."
        action={
          <button
            type="button"
            onClick={handleResetDefaults}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-sidebar"
          >
            <RotateCcw size={14} strokeWidth={1.5} />
            <span>Reset ke Default</span>
          </button>
        }
      >
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {VAD_PRIMARY_FIELDS.map((spec) => (
            <Field
              key={spec.key}
              label={spec.label}
              envKey={spec.key}
              htmlFor={`vad-${spec.key}`}
              hint={spec.hint}
              modified={Object.prototype.hasOwnProperty.call(store.draft, spec.key)}
            >
              <input
                id={`vad-${spec.key}`}
                type="number"
                step={spec.step}
                value={store.getValue(spec.key)}
                onChange={(e) => store.setField(spec.key, e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          ))}
        </div>
      </SectionCard>

      {/* Advanced Spectral VAD */}
      <SectionCard
        title="Parameter Spektral VAD Lanjutan"
        description="Pengaturan tambahan untuk menjaga keakuratan deteksi di lingkungan dengan derau stabil."
      >
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {VAD_ADVANCED_FIELDS.map((spec) => (
            <Field
              key={spec.key}
              label={spec.label}
              envKey={spec.key}
              htmlFor={`vad-${spec.key}`}
              hint={spec.hint}
              modified={Object.prototype.hasOwnProperty.call(store.draft, spec.key)}
            >
              <input
                id={`vad-${spec.key}`}
                type="number"
                step={spec.step}
                value={store.getValue(spec.key)}
                onChange={(e) => store.setField(spec.key, e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          ))}
        </div>
      </SectionCard>

      {/* Whisper STT Anti-Hallucination */}
      <SectionCard
        title="Anti-Halusinasi Whisper (STT)"
        description="Filter pra-transkripsi, prompt konteks bahasa Indonesia, dan daftar frasa halusinasi."
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {STT_NUMERIC_FIELDS.map((spec) => (
              <Field
                key={spec.key}
                label={spec.label}
                envKey={spec.key}
                htmlFor={`stt-${spec.key}`}
                hint={spec.hint}
                modified={Object.prototype.hasOwnProperty.call(store.draft, spec.key)}
              >
                <input
                  id={`stt-${spec.key}`}
                  type="number"
                  step={spec.step}
                  value={store.getValue(spec.key)}
                  onChange={(e) => store.setField(spec.key, e.target.value)}
                  className={`${INPUT_CLASS} font-mono tabular-nums`}
                />
              </Field>
            ))}
          </div>

          <div className="space-y-5 border-t border-hairline pt-5">
            <Field
              label="Prompt Konteks Whisper"
              envKey="STT_PROMPT"
              htmlFor="stt-prompt"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'STT_PROMPT')}
              hint="Membantu Whisper menjaga konteks bahasa Indonesia dan menekan transkrip melantur."
            >
              <input
                id="stt-prompt"
                type="text"
                value={store.getValue('STT_PROMPT')}
                onChange={(e) => store.setField('STT_PROMPT', e.target.value)}
                className={INPUT_CLASS}
              />
            </Field>

            <Field
              label="Daftar Blokir Frasa Halusinasi (pisahkan dengan |)"
              envKey="STT_HALLUCINATION_BLOCKLIST"
              htmlFor="stt-blocklist"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'STT_HALLUCINATION_BLOCKLIST',
              )}
              hint="Frasa yang sering muncul palsu saat audio tipis/hening, dipisahkan tanda pipa (|)."
            >
              <textarea
                id="stt-blocklist"
                rows={3}
                value={store.getValue('STT_HALLUCINATION_BLOCKLIST')}
                onChange={(e) => store.setField('STT_HALLUCINATION_BLOCKLIST', e.target.value)}
                className={`${INPUT_CLASS} font-mono text-xs leading-relaxed`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
