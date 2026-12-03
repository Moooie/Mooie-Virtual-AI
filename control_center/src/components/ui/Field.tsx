import type { ReactNode } from 'react';

interface FieldProps {
  label: string;
  envKey?: string;
  hint?: string;
  htmlFor?: string;
  modified?: boolean;
  children: ReactNode;
  className?: string;
}

export function Field({
  label,
  envKey,
  hint,
  htmlFor,
  modified = false,
  children,
  className = '',
}: FieldProps) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label
          htmlFor={htmlFor}
          className="flex items-center gap-2 text-xs font-semibold text-ink"
        >
          <span>{label}</span>
          {modified ? (
            <span className="rounded-md bg-accent-primary/12 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-accent-primary">
              Diubah
            </span>
          ) : null}
        </label>
        {envKey ? (
          <code className="rounded bg-subtle px-1.5 py-0.5 font-mono text-[11px] text-muted">
            {envKey}
          </code>
        ) : null}
      </div>
      {children}
      {hint ? <p className="text-xs leading-relaxed text-muted">{hint}</p> : null}
    </div>
  );
}

export const INPUT_CLASS =
  'w-full rounded-md border border-hairline bg-surface px-3 py-1.5 text-sm text-ink placeholder:text-muted/65 transition-colors duration-150 hover:border-strong focus:border-accent-primary focus:outline-none disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted';

export const SELECT_CLASS =
  'w-full rounded-md border border-hairline bg-surface px-3 py-1.5 text-sm text-ink transition-colors duration-150 hover:border-strong focus:border-accent-primary focus:outline-none disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted';
