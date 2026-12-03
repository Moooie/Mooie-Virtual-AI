import { useState, type KeyboardEvent } from 'react';
import { Plus, X } from 'lucide-react';

interface TagInputProps {
  id?: string;
  value: string;
  onChange: (nextCsv: string) => void;
  placeholder?: string;
}

function parseTags(csv: string): string[] {
  return csv
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
}

export function TagInput({
  id,
  value,
  onChange,
  placeholder = 'Ketik kata lalu tekan Enter...',
}: TagInputProps) {
  const [input, setInput] = useState('');
  const tags = parseTags(value);

  function addTag(raw: string) {
    const cleaned = raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (cleaned.length === 0) return;
    const next = [...tags];
    for (const item of cleaned) {
      if (!next.some((existing) => existing.toLowerCase() === item.toLowerCase())) {
        next.push(item);
      }
    }
    onChange(next.join(', '));
    setInput('');
  }

  function removeTag(index: number) {
    const next = tags.filter((_, idx) => idx !== index);
    onChange(next.join(', '));
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      addTag(input);
    } else if (e.key === 'Backspace' && input.length === 0 && tags.length > 0) {
      removeTag(tags.length - 1);
    }
  }

  return (
    <div className="rounded-md border border-hairline bg-surface p-2 transition-colors duration-150 focus-within:border-accent-primary hover:border-strong">
      <div className="flex flex-wrap items-center gap-1.5">
        {tags.map((tag, idx) => (
          <span
            key={`${tag}-${idx}`}
            className="inline-flex items-center gap-1 rounded-md border border-hairline bg-subtle px-2 py-0.5 text-xs font-medium text-ink"
          >
            <span>{tag}</span>
            <button
              type="button"
              aria-label={`Hapus ${tag}`}
              onClick={() => removeTag(idx)}
              className="rounded p-0.5 text-muted transition-colors duration-150 hover:text-status-danger"
            >
              <X size={12} strokeWidth={1.5} />
            </button>
          </span>
        ))}
        <div className="flex min-w-[160px] flex-1 items-center gap-1">
          <input
            id={id}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={tags.length === 0 ? placeholder : 'Tambah item...'}
            className="w-full bg-transparent px-1 py-0.5 text-sm text-ink placeholder:text-muted/65 focus:outline-none"
          />
          {input.trim().length > 0 ? (
            <button
              type="button"
              onClick={() => addTag(input)}
              className="inline-flex shrink-0 items-center gap-1 rounded-md border border-hairline bg-subtle px-2 py-0.5 text-xs font-medium text-ink hover:border-strong"
            >
              <Plus size={13} strokeWidth={1.5} />
              Tambah
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
