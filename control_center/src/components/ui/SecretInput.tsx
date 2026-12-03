import { useState } from 'react';
import { Eye, EyeOff, Loader2 } from 'lucide-react';
import { revealSecret } from '../../lib/tauriApi';
import { INPUT_CLASS } from './Field';

interface SecretInputProps {
  id?: string;
  envKey: string;
  hasValue: boolean;
  draftValue?: string;
  onChange: (value: string) => void;
  placeholder?: string;
}

export function SecretInput({
  id,
  envKey,
  hasValue,
  draftValue,
  onChange,
  placeholder = 'Masukkan nilai rahasia baru...',
}: SecretInputProps) {
  const [revealed, setRevealed] = useState(false);
  const [loadedSecret, setLoadedSecret] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isDirty = draftValue !== undefined;
  const displayValue = isDirty
    ? draftValue
    : revealed
      ? (loadedSecret ?? '')
      : '';

  async function handleToggleReveal() {
    if (revealed) {
      setRevealed(false);
      if (!isDirty) {
        setLoadedSecret(null);
      }
      return;
    }

    if (isDirty) {
      setRevealed(true);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const value = await revealSecret(envKey);
      setLoadedSecret(value);
      setRevealed(true);
    } catch (err) {
      setError(`Gagal membaca rahasia: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  }

  const effectivePlaceholder =
    !isDirty && !revealed && hasValue
      ? 'Tersimpan di .env (klik Tampilkan atau ketik untuk mengganti)'
      : placeholder;

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <div className="relative flex-1">
          <input
            id={id}
            type={revealed ? 'text' : 'password'}
            value={displayValue}
            onChange={(e) => onChange(e.target.value)}
            placeholder={effectivePlaceholder}
            autoComplete="off"
            spellCheck={false}
            className={`${INPUT_CLASS} font-mono text-xs pr-24`}
          />
          {!isDirty && !revealed && hasValue ? (
            <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded bg-subtle px-1.5 py-0.5 font-mono text-[10px] font-medium text-status-running">
              Terisi
            </span>
          ) : null}
          {!isDirty && !revealed && !hasValue ? (
            <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded bg-subtle px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted">
              Kosong
            </span>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => void handleToggleReveal()}
          disabled={loading}
          className="inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-md border border-hairline bg-subtle px-3 text-xs font-medium text-ink transition-colors duration-150 hover:border-strong hover:bg-sidebar disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? (
            <Loader2 size={15} strokeWidth={1.5} className="animate-spin" />
          ) : revealed ? (
            <EyeOff size={15} strokeWidth={1.5} />
          ) : (
            <Eye size={15} strokeWidth={1.5} />
          )}
          <span>{revealed ? 'Sembunyikan' : 'Tampilkan'}</span>
        </button>
      </div>
      {error ? <p className="text-xs text-status-danger">{error}</p> : null}
    </div>
  );
}
