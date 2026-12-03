import { useState } from 'react';
import { CheckCircle2, KeyRound, Loader2, PlugZap, XCircle } from 'lucide-react';
import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SecretInput } from '../../components/ui/SecretInput';
import { SectionCard } from '../../components/ui/SectionCard';
import type { AppStore } from '../../hooks/useAppStore';
import { testNineRouterConnection } from '../../lib/tauriApi';
import type { NineRouterTestResult } from '../../types/mooie';

interface ApiVaultPageProps {
  store: AppStore;
}

export function ApiVaultPage({ store }: ApiVaultPageProps) {
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<NineRouterTestResult | null>(null);

  async function handleTestNineRouter() {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testNineRouterConnection();
      setTestResult(res);
      store.notify(
        res.ok
          ? `Koneksi 9router berhasil (HTTP ${res.status}).`
          : `Tes 9router gagal (HTTP ${res.status}): ${res.message}`,
        res.ok ? 'success' : 'error',
      );
    } catch (err) {
      const msg = String(err);
      setTestResult({ ok: false, status: 0, message: msg });
      store.notify(`Gagal menguji koneksi 9router: ${msg}`, 'error');
    } finally {
      setTesting(false);
    }
  }

  function hasSecretValue(key: string): boolean {
    return Boolean(store.getEntry(key)?.has_value);
  }

  function draftSecret(key: string): string | undefined {
    return Object.prototype.hasOwnProperty.call(store.draft, key)
      ? store.draft[key]
      : undefined;
  }

  return (
    <div className="space-y-6">
      {/* Vault Security Notice */}
      <div className="flex items-start gap-3 rounded-lg border border-hairline bg-surface px-4 py-3 text-xs">
        <KeyRound size={16} strokeWidth={1.5} className="mt-0.5 shrink-0 text-accent-primary" />
        <p className="leading-relaxed text-muted">
          Nilai rahasia tidak pernah dimuat ke UI secara otomatis. Klik{' '}
          <span className="font-semibold text-ink">Tampilkan</span> untuk membaca nilai spesifik dari{' '}
          <code className="font-mono">.env</code> lokal, atau ketik nilai baru lalu simpan. Kunci rahasia yang tidak disentuh tidak akan pernah tertimpa.
        </p>
      </div>

      {/* 9router & LLM / VLM */}
      <SectionCard
        title="9router & Model LLM / Vision"
        description="Endpoint penyedia model bahasa utama serta nama model LLM dan VLM."
        action={
          <button
            type="button"
            disabled={testing}
            onClick={() => void handleTestNineRouter()}
            className="inline-flex items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3 py-1.5 text-xs font-semibold text-ink transition-colors duration-150 hover:border-strong hover:bg-sidebar disabled:cursor-not-allowed disabled:opacity-55"
          >
            {testing ? (
              <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
            ) : (
              <PlugZap size={14} strokeWidth={1.5} />
            )}
            <span>Test Endpoint 9router</span>
          </button>
        }
      >
        <div className="space-y-5">
          {testResult ? (
            <div
              className={`flex items-center justify-between gap-3 rounded-md border px-3.5 py-2.5 text-xs ${
                testResult.ok
                  ? 'border-status-running/35 bg-status-running/8 text-status-running'
                  : 'border-status-danger/35 bg-status-danger/8 text-status-danger'
              }`}
            >
              <div className="flex items-center gap-2">
                {testResult.ok ? (
                  <CheckCircle2 size={15} strokeWidth={1.5} />
                ) : (
                  <XCircle size={15} strokeWidth={1.5} />
                )}
                <span className="font-medium">{testResult.message}</span>
              </div>
              <span className="shrink-0 font-mono font-semibold tabular-nums">
                HTTP {testResult.status}
              </span>
            </div>
          ) : null}

          <Field
            label="Base URL 9router"
            envKey="NINEROUTER_BASE_URL"
            htmlFor="env-9router-url"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'NINEROUTER_BASE_URL')}
            hint="Default lokal: http://localhost:20128/v1"
          >
            <input
              id="env-9router-url"
              type="url"
              value={store.getValue('NINEROUTER_BASE_URL')}
              onChange={(e) => store.setField('NINEROUTER_BASE_URL', e.target.value)}
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
          </Field>

          <Field
            label="API Key 9router"
            envKey="NINEROUTER_API_KEY"
            htmlFor="env-9router-key"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'NINEROUTER_API_KEY')}
          >
            <SecretInput
              id="env-9router-key"
              envKey="NINEROUTER_API_KEY"
              hasValue={hasSecretValue('NINEROUTER_API_KEY')}
              draftValue={draftSecret('NINEROUTER_API_KEY')}
              onChange={(val) => store.setField('NINEROUTER_API_KEY', val)}
            />
          </Field>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field
              label="Model LLM Utama"
              envKey="LLM_MODEL"
              htmlFor="env-llm-model"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'LLM_MODEL')}
              hint="Model percakapan teks dan penalaran utama Mooie."
            >
              <input
                id="env-llm-model"
                type="text"
                value={store.getValue('LLM_MODEL')}
                onChange={(e) => store.setField('LLM_MODEL', e.target.value)}
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
            </Field>

            <Field
              label="Model Vision (VLM)"
              envKey="VLM_MODEL"
              htmlFor="env-vlm-model"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'VLM_MODEL')}
              hint="Model analisis tangkapan layar game dan gambar."
            >
              <input
                id="env-vlm-model"
                type="text"
                value={store.getValue('VLM_MODEL')}
                onChange={(e) => store.setField('VLM_MODEL', e.target.value)}
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>

      {/* Groq STT & Fish Audio TTS */}
      <SectionCard
        title="Groq Whisper (STT) & Fish Audio (TTS)"
        description="Kredensial transkripsi suara dan sintesis vokal Mooie."
      >
        <div className="space-y-5">
          <Field
            label="Groq API Key (Whisper STT)"
            envKey="GROQ_API_KEY"
            htmlFor="env-groq-key"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'GROQ_API_KEY')}
          >
            <SecretInput
              id="env-groq-key"
              envKey="GROQ_API_KEY"
              hasValue={hasSecretValue('GROQ_API_KEY')}
              draftValue={draftSecret('GROQ_API_KEY')}
              onChange={(val) => store.setField('GROQ_API_KEY', val)}
            />
          </Field>

          <Field
            label="Fish Audio API Key"
            envKey="FISH_API_KEY"
            htmlFor="env-fish-key"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'FISH_API_KEY')}
          >
            <SecretInput
              id="env-fish-key"
              envKey="FISH_API_KEY"
              hasValue={hasSecretValue('FISH_API_KEY')}
              draftValue={draftSecret('FISH_API_KEY')}
              onChange={(val) => store.setField('FISH_API_KEY', val)}
            />
          </Field>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field
              label="Fish Audio Model ID"
              envKey="FISH_MODEL_ID"
              htmlFor="env-fish-model"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'FISH_MODEL_ID')}
            >
              <SecretInput
                id="env-fish-model"
                envKey="FISH_MODEL_ID"
                hasValue={hasSecretValue('FISH_MODEL_ID')}
                draftValue={draftSecret('FISH_MODEL_ID')}
                onChange={(val) => store.setField('FISH_MODEL_ID', val)}
                placeholder="Masukkan Fish Model ID..."
              />
            </Field>

            <Field
              label="Fish TTS Engine"
              envKey="FISH_TTS_ENGINE"
              htmlFor="env-fish-engine"
              modified={Object.prototype.hasOwnProperty.call(store.draft, 'FISH_TTS_ENGINE')}
              hint="Contoh: s2.1-pro-free atau speech-1.6."
            >
              <input
                id="env-fish-engine"
                type="text"
                value={store.getValue('FISH_TTS_ENGINE')}
                onChange={(e) => store.setField('FISH_TTS_ENGINE', e.target.value)}
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>

      {/* Discord Bot Token */}
      <SectionCard
        title="Discord Bot"
        description="Token bot Discord untuk layanan discord_bot.py (memerlukan restart Discord Bot setelah diubah)."
      >
        <Field
          label="Discord Bot Token"
          envKey="DISCORD_BOT_TOKEN"
          htmlFor="env-discord-token"
          modified={Object.prototype.hasOwnProperty.call(store.draft, 'DISCORD_BOT_TOKEN')}
        >
          <SecretInput
            id="env-discord-token"
            envKey="DISCORD_BOT_TOKEN"
            hasValue={hasSecretValue('DISCORD_BOT_TOKEN')}
            draftValue={draftSecret('DISCORD_BOT_TOKEN')}
            onChange={(val) => store.setField('DISCORD_BOT_TOKEN', val)}
          />
        </Field>
      </SectionCard>
    </div>
  );
}
