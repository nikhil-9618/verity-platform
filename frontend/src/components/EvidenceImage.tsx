import { useState } from 'react';
import { ImageOff, Loader2 } from 'lucide-react';
import { resolveMediaUrl } from '../services/mediaUrl';

interface EvidenceImageProps {
  src: string | null | undefined;
  alt: string;
  className?: string;
  imgClassName?: string;
  fallbackLabel?: string;
}

/**
 * Private evidence image with its own loading and error state.
 *
 * The wrapper always keeps a full width and a minimum height, so the layout
 * does not collapse when the signed link is missing, expired or slow.
 */
export function EvidenceImage({
  src,
  alt,
  className = '',
  imgClassName = 'h-auto w-full object-contain',
  fallbackLabel = 'This evidence image could not be loaded. Use Refresh links to request new signed links.',
}: EvidenceImageProps) {
  const url = resolveMediaUrl(src);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [loadedUrl, setLoadedUrl] = useState(url);

  if (url !== loadedUrl) {
    setLoadedUrl(url);
    setStatus('loading');
  }

  if (!url || status === 'error') {
    return (
      <div
        className={`flex min-h-[96px] w-full flex-col items-center justify-center gap-2 rounded-sm border border-dashed border-slate-800 bg-ink-950/60 px-4 py-6 text-center text-[11px] text-slate-500 ${className}`}
        data-testid="evidence-image-fallback"
        role="img"
        aria-label={alt}
      >
        <ImageOff className="h-4 w-4" aria-hidden />
        <span>{url ? fallbackLabel : 'No signed evidence link is available for this item.'}</span>
      </div>
    );
  }

  return (
    <div className={`relative flex min-h-[96px] w-full items-center justify-center overflow-hidden bg-ink-950/40 ${className}`} data-testid="evidence-image">
      {status === 'loading' && (
        <div className="absolute inset-0 flex w-full items-center justify-center gap-2 text-[11px] text-slate-500" aria-live="polite">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
          <span>Loading evidence image…</span>
        </div>
      )}
      <img
        src={url}
        alt={alt}
        decoding="async"
        onLoad={() => setStatus('ready')}
        onError={() => setStatus('error')}
        className={`${imgClassName} ${status === 'ready' ? '' : 'opacity-0'}`}
      />
    </div>
  );
}
