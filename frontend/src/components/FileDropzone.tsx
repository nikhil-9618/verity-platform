import { useRef, useState } from 'react';
import { FileText, Upload, X } from 'lucide-react';
import { Button, cn } from './ui';
import { formatBytes } from '../utils/format';

export function FileDropzone({
  accept,
  hint,
  file,
  onFile,
  disabled = false,
  maxMb = 50,
  label = 'Select media file',
}: {
  accept: string;
  hint?: string;
  file: File | null;
  onFile: (file: File | null) => void;
  disabled?: boolean;
  maxMb?: number;
  label?: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const allowed = accept
    .split(',')
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean);

  const handleCandidate = (candidate: File | null) => {
    setError(null);
    if (!candidate) return;
    const ext = `.${candidate.name.split('.').pop()?.toLowerCase() ?? ''}`;
    if (allowed.length && !allowed.includes(ext) && !allowed.includes(candidate.type)) {
      setError(`Unsupported file type. Allowed formats: ${accept}.`);
      return;
    }
    if (candidate.size <= 0) {
      setError('The selected file is empty.');
      return;
    }
    if (candidate.size > maxMb * 1024 * 1024) {
      setError(`File is larger than the ${maxMb} MB limit.`);
      return;
    }
    onFile(candidate);
  };

  return (
    <div>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (disabled) return;
          handleCandidate(event.dataTransfer.files?.[0] ?? null);
        }}
        className={cn(
          'rounded-sm border border-dashed p-2.5 transition-colors duration-100',
          dragging ? 'border-cyan-300 bg-cyan-400/10' : 'border-slate-700 bg-ink-950/40',
          disabled && 'opacity-60',
        )}
      >
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          className="sr-only"
          aria-label={label}
          disabled={disabled}
          onChange={(event) => {
            handleCandidate(event.target.files?.[0] ?? null);
            event.target.value = '';
          }}
        />
        {file ? (
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
              <FileText className="h-4 w-4" aria-hidden />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-medium text-white" title={file.name}>
                {file.name}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                {formatBytes(file.size)} · {file.type || 'binary'} · ready to upload
              </p>
              <div className="mt-2 flex items-center gap-2">
                <Button size="sm" variant="secondary" icon={Upload} disabled={disabled} onClick={() => inputRef.current?.click()}>
                  Replace
                </Button>
                <Button size="sm" variant="ghost" icon={X} disabled={disabled} onClick={() => onFile(null)}>
                  Remove
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-slate-700 bg-ink-850 text-slate-400">
              <Upload className="h-4 w-4" aria-hidden />
            </div>
            <p className="text-xs text-slate-300">Drag a file here or select one.</p>
            <Button size="sm" variant="secondary" icon={Upload} disabled={disabled} onClick={() => inputRef.current?.click()}>
              {label}
            </Button>
            <p className="ml-auto font-mono text-[10px] text-slate-500">{accept.replace(/,/g, ' · ')}</p>
          </div>
        )}
      </div>
      {error && (
        <p className="mt-2 text-xs text-rose-300" role="alert">
          {error}
        </p>
      )}
      {hint && !error && <p className="mt-2 text-xs leading-relaxed text-slate-500">{hint}</p>}
    </div>
  );
}
