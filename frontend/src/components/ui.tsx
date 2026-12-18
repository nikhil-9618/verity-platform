import { useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Info,
  Loader2,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import { formatScore } from '../utils/format';

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

const TONES: Record<string, string> = {
  GENUINE: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300',
  SUSPICIOUS: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  INCONCLUSIVE: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  ERROR: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  FAILED: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  PENDING: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  PROVISIONAL: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  REVIEW: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  VERIFIED: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300',
  COMPLETED: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300',
  QUEUED: 'border-sky-500/35 bg-sky-500/10 text-sky-300',
  RUNNING: 'border-cyan-500/35 bg-cyan-500/10 text-cyan-300',
  HIGH: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  MEDIUM: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  LOW: 'border-sky-500/35 bg-sky-500/10 text-sky-300',
  NOT_AVAILABLE: 'border-slate-600/60 bg-slate-700/20 text-slate-400',
  EXPIRED: 'border-slate-600/60 bg-slate-700/20 text-slate-400',
  NEUTRAL: 'border-slate-700 bg-slate-800/60 text-slate-300',
  CYAN: 'border-cyan-500/35 bg-cyan-500/10 text-cyan-300',
  VIOLET: 'border-violet-500/35 bg-violet-500/10 text-violet-300',
};

export function toneFor(value?: string | null): string {
  if (!value) return TONES.NEUTRAL;
  const key = value.toUpperCase();
  if (TONES[key]) return TONES[key];
  if (key.includes('DEVELOPMENT') || key.includes('CALIBRATION')) return TONES.INCONCLUSIVE;
  if (key.includes('AVAILABLE') && !key.includes('NOT_')) return TONES.CYAN;
  return TONES.NEUTRAL;
}

export function Badge({
  value,
  label,
  tone,
  dot = true,
  className,
}: {
  value: string;
  label?: string;
  tone?: string;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'inline-flex max-w-full items-center gap-1.5 truncate rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.09em]',
        toneFor(tone ?? value),
        className,
      )}
      title={label ?? value}
    >
      {dot && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current" aria-hidden />}
      <span className="truncate">{label ?? value.replace(/_/g, ' ')}</span>
    </span>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
type ButtonSize = 'sm' | 'md';

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-cyan-400 text-ink-950 hover:bg-cyan-300 border border-cyan-300/60 font-semibold shadow-[0_8px_24px_-12px_rgba(34,211,238,0.8)]',
  secondary: 'border border-slate-700 bg-slate-800/60 text-slate-100 hover:border-slate-500 hover:bg-slate-800',
  ghost: 'border border-transparent text-slate-300 hover:bg-slate-800/60 hover:text-white',
  danger: 'border border-rose-500/40 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20',
};

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  loading = false,
  icon: Icon,
  className,
  disabled,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: LucideIcon;
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={cn(
        'inline-flex items-center justify-center gap-2 rounded-lg transition focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50',
        size === 'sm' ? 'px-2.5 py-1.5 text-xs' : 'px-4 py-2.5 text-sm',
        BUTTON_VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {loading ? (
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
      ) : Icon ? (
        <Icon className="h-4 w-4 shrink-0" aria-hidden />
      ) : null}
      {children}
    </button>
  );
}

export function panelClass(className?: string): string {
  return cn('panel', className);
}

export function Card({ children, className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={panelClass(className)} {...rest}>
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  description,
  kicker,
  actions,
  icon: Icon,
  className,
}: {
  title: string;
  description?: ReactNode;
  kicker?: string;
  actions?: ReactNode;
  icon?: LucideIcon;
  className?: string;
}) {
  return (
    <div className={cn('flex flex-wrap items-start justify-between gap-3 border-b border-slate-800/70 px-5 py-4', className)}>
      <div className="min-w-0">
        {kicker && <div className="kicker mb-1">{kicker}</div>}
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-white">
          {Icon && <Icon className="h-4 w-4 text-cyan-300" aria-hidden />}
          {title}
        </h2>
        {description && <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function PageHeader({
  kicker,
  title,
  description,
  actions,
}: {
  kicker: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0 max-w-3xl">
        <div className="kicker mb-2 flex items-center gap-2">
          <span className="h-1.5 w-1.5 rounded-full bg-cyan-300" aria-hidden />
          {kicker}
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-white md:text-[32px] md:leading-tight">{title}</h1>
        {description && <p className="mt-2 text-sm leading-relaxed text-slate-400">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

const ALERT_TONES = {
  info: { box: 'border-sky-500/30 bg-sky-500/[0.07] text-sky-100', icon: Info, iconColor: 'text-sky-300' },
  warning: { box: 'border-amber-500/35 bg-amber-500/[0.07] text-amber-100', icon: AlertTriangle, iconColor: 'text-amber-300' },
  danger: { box: 'border-rose-500/35 bg-rose-500/[0.07] text-rose-100', icon: XCircle, iconColor: 'text-rose-300' },
  success: { box: 'border-emerald-500/35 bg-emerald-500/[0.07] text-emerald-100', icon: CheckCircle2, iconColor: 'text-emerald-300' },
};

export function Alert({
  tone = 'info',
  title,
  children,
  className,
  actions,
}: {
  tone?: keyof typeof ALERT_TONES;
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  actions?: ReactNode;
}) {
  const style = ALERT_TONES[tone];
  const Icon = style.icon;
  return (
    <div className={cn('flex items-start gap-3 rounded-xl border px-4 py-3 text-sm', style.box, className)} role={tone === 'danger' ? 'alert' : undefined}>
      <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', style.iconColor)} aria-hidden />
      <div className="min-w-0 flex-1">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className={cn('text-[13px] leading-relaxed', title ? 'mt-0.5 opacity-90' : '')}>{children}</div>}
      </div>
      {actions && <div className="shrink-0">{actions}</div>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('h-4 w-4 animate-spin text-cyan-300', className)} aria-hidden />;
}

export function LoadingPanel({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-800/70 bg-ink-900/40 px-6 py-14 text-center">
      <Spinner className="h-6 w-6" />
      <p className="text-sm text-slate-400">{label}</p>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-800 bg-ink-900/30 px-6 py-12 text-center', className)}>
      {Icon && (
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-slate-700 bg-slate-800/50 text-slate-400">
          <Icon className="h-5 w-5" aria-hidden />
        </div>
      )}
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      {description && <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  required,
  children,
  className,
}: {
  label: string;
  htmlFor?: string;
  hint?: ReactNode;
  error?: string | null;
  required?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <label htmlFor={htmlFor} className="field-label">
        {label}
        {required && <span className="ml-0.5 text-cyan-300">*</span>}
      </label>
      {children}
      {error ? (
        <p className="mt-1.5 text-xs text-rose-300">{error}</p>
      ) : hint ? (
        <p className="mt-1.5 text-xs leading-relaxed text-slate-500">{hint}</p>
      ) : null}
    </div>
  );
}

export function KeyValue({ label, value, mono = false }: { label: string; value: ReactNode; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">{label}</dt>
      <dd className={cn('mt-1 break-words text-sm text-slate-200', mono && 'font-mono text-[13px]')}>{value}</dd>
    </div>
  );
}

export function ScoreBar({
  score,
  thresholdLow,
  thresholdHigh,
  classification,
  compact = false,
}: {
  score: number | null | undefined;
  thresholdLow?: number | null;
  thresholdHigh?: number | null;
  classification?: string | null;
  compact?: boolean;
}) {
  const pct = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`;
  const low = typeof thresholdLow === 'number' ? thresholdLow : null;
  const high = typeof thresholdHigh === 'number' ? thresholdHigh : null;
  const hasScore = typeof score === 'number' && !Number.isNaN(score);
  const aria = hasScore
    ? `Decision score ${formatScore(score)} on a 0 to 1 scale. Low threshold ${low ?? 'not set'}, high threshold ${high ?? 'not set'}. Classification ${classification ?? 'unavailable'}.`
    : `No decision score available. Classification ${classification ?? 'unavailable'}.`;
  return (
    <div role="img" aria-label={aria}>
      <div className={cn('relative overflow-hidden rounded-full border border-slate-700/80 bg-ink-950', compact ? 'h-1.5' : 'h-2.5')}>
        <div className="absolute inset-y-0 left-0 w-[35%] bg-amber-400/10" />
        <div className="absolute inset-y-0 left-[35%] right-[25%] bg-cyan-400/10" />
        <div className="absolute inset-y-0 right-0 w-[25%] bg-rose-500/10" />
        {hasScore && (
          <div
            className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-cyan-500/70 via-cyan-300 to-rose-400"
            style={{ width: pct(score as number) }}
          />
        )}
        {low != null && (
          <span className="absolute inset-y-0 w-px bg-amber-300/90" style={{ left: pct(low) }} title={`Low threshold ${formatScore(low)}`} />
        )}
        {high != null && (
          <span className="absolute inset-y-0 w-px bg-rose-300" style={{ left: pct(high) }} title={`High threshold ${formatScore(high)}`} />
        )}
        {hasScore && (
          <span
            className="absolute top-1/2 h-3.5 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white shadow"
            style={{ left: pct(Math.min(1, Math.max(0, score as number))) }}
          />
        )}
      </div>
      {!compact && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-slate-500">
          <span>0.0 · GENUINE region</span>
          <span>
            LOW {low != null ? formatScore(low) : '—'} · HIGH {high != null ? formatScore(high) : '—'}
          </span>
          <span>SUSPICIOUS region · 1.0</span>
        </div>
      )}
    </div>
  );
}

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: Array<{ id: string; label: string; icon?: LucideIcon }>;
  active: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-800 bg-ink-900/60 p-1" role="tablist">
      {tabs.map((tab) => {
        const Icon = tab.icon;
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(tab.id)}
            className={cn(
              'inline-flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition',
              selected ? 'bg-cyan-400/15 text-cyan-200 shadow-[inset_0_0_0_1px_rgba(34,211,238,0.3)]' : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200',
            )}
          >
            {Icon && <Icon className="h-3.5 w-3.5" aria-hidden />}
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to legacy copy
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

export function CopyButton({ value, label = 'Copy', compact = false }: { value: string; label?: string; compact?: boolean }) {
  const [state, setState] = useState<'idle' | 'done' | 'failed'>('idle');
  const onCopy = async () => {
    const ok = await copyText(value);
    setState(ok ? 'done' : 'failed');
    window.setTimeout(() => setState('idle'), 1800);
  };
  return (
    <Button
      type="button"
      variant="secondary"
      size="sm"
      onClick={onCopy}
      icon={state === 'done' ? Check : Copy}
      aria-label={label}
    >
      {compact ? null : state === 'done' ? 'Copied' : state === 'failed' ? 'Copy failed' : label}
    </Button>
  );
}
