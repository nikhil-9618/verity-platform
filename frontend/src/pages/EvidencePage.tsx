import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Eye, FileSearch, RefreshCw, X } from 'lucide-react';
import { Alert, Badge, Button, EmptyState, LoadingPanel, PageHeader } from '../components/ui';
import { api, errorMessage } from '../services/api';
import { resolveMediaUrl } from '../services/mediaUrl';
import type { EvidenceItem } from '../types';
import { formatDateTime, formatScore, formatSeconds, prettyLabel } from '../utils/format';

const EVIDENCE_TYPES = [
  'AUDIO_SPECTROGRAM',
  'VIDEO_FRAME',
  'VIDEO_TIMELINE',
  'TEMPORAL_INCONSISTENCY',
  'AUDIO_SEGMENT',
  'VIDEO_SEGMENT',
];

function numericJobId(jobId?: string | null): string | null {
  if (!jobId) return null;
  const match = jobId.match(/(\d+)$/);
  return match ? String(Number(match[1])) : null;
}

function evidenceTime(item: EvidenceItem): string {
  if (item.start_seconds != null && item.end_seconds != null) {
    return `${formatSeconds(item.start_seconds)}–${formatSeconds(item.end_seconds)}`;
  }
  if (item.frame_index != null) return `frame ${item.frame_index}`;
  if (item.start_seconds != null) return formatSeconds(item.start_seconds);
  return '—';
}

export function EvidencePage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const jobFilter = searchParams.get('job');
  const [items, setItems] = useState<EvidenceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mediaType, setMediaType] = useState('');
  const [type, setType] = useState('');
  const [preview, setPreview] = useState<{ url: string; alt: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      params.set('limit', '300');
      if (jobFilter) params.set('job_id', jobFilter);
      if (mediaType) params.set('media_type', mediaType);
      if (type) params.set('type', type);
      const res = await api.get<{ items: EvidenceItem[] }>(`/evidence?${params.toString()}`);
      setItems(res.items);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [jobFilter, mediaType, type]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!preview) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPreview(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [preview]);

  const hasFilters = Boolean(jobFilter || mediaType || type);

  return (
    <div className="space-y-3">
      <PageHeader
        kicker="Records"
        title="Evidence explorer"
        actions={
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        }
      />

      <div className="flex flex-wrap items-end gap-3 border-y border-slate-800 py-2">
        <div>
          <label htmlFor="evidence-media" className="field-label">Pipeline</label>
          <select id="evidence-media" className="select w-36" value={mediaType} onChange={(event) => setMediaType(event.target.value)}>
            <option value="">All pipelines</option>
            <option value="AUDIO">Audio</option>
            <option value="VIDEO">Video</option>
          </select>
        </div>
        <div>
          <label htmlFor="evidence-type" className="field-label">Evidence type</label>
          <select id="evidence-type" className="select w-52" value={type} onChange={(event) => setType(event.target.value)}>
            <option value="">All evidence types</option>
            {EVIDENCE_TYPES.map((t) => (
              <option key={t} value={t}>{prettyLabel(t)}</option>
            ))}
          </select>
        </div>
        {hasFilters && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setMediaType('');
              setType('');
              if (jobFilter) setSearchParams({});
            }}
          >
            Clear filters
          </Button>
        )}
        <span className="ml-auto font-mono text-xs text-slate-500">
          {items.length} item{items.length === 1 ? '' : 's'}
          {jobFilter ? ` · job #${jobFilter}` : ''}
        </span>
      </div>

      {error && (
        <Alert tone="danger" title="Could not load evidence">
          {error}
        </Alert>
      )}

      {loading && items.length === 0 ? (
        <LoadingPanel label="Loading evidence items…" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No evidence items found"
          description={hasFilters ? 'No evidence matches these filters.' : 'Evidence appears after an analysis completes.'}
        />
      ) : (
        <div className="overflow-x-auto border border-slate-800">
          <table className="data-table min-w-[980px]">
            <thead>
              <tr>
                <th className="w-14">Preview</th>
                <th>Type</th>
                <th>Source</th>
                <th>Media</th>
                <th>Timestamp</th>
                <th>Score</th>
                <th>Classification</th>
                <th>Recorded</th>
                <th className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const jobNum = numericJobId(item.job_id);
                return (
                  <tr key={item.id}>
                    <td>
                      {item.artifact_url ? (
                        <button
                          type="button"
                          onClick={() =>
                            setPreview({
                              url: resolveMediaUrl(item.artifact_url) ?? '',
                              alt: `${prettyLabel(item.type)} artifact for ${item.job_id ?? 'job'}`,
                            })
                          }
                          className="block h-9 w-12 overflow-hidden border border-slate-700 bg-ink-950"
                          aria-label="Open evidence image preview"
                        >
                          <img
                            src={resolveMediaUrl(item.artifact_url) ?? undefined}
                            alt=""
                            loading="lazy"
                            className="h-full w-full object-cover"
                          />
                        </button>
                      ) : (
                        <span className="flex h-9 w-12 items-center justify-center border border-slate-800 bg-ink-950 text-slate-600">
                          <FileSearch className="h-3.5 w-3.5" aria-hidden />
                        </span>
                      )}
                    </td>
                    <td>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge value={item.type} tone={item.type === 'TEMPORAL_INCONSISTENCY' ? 'REVIEW' : 'NEUTRAL'} dot={false} />
                        {item.label && (
                          <Badge
                            value={item.label}
                            tone={/suspicious|high|manipulat/i.test(item.label) ? 'SUSPICIOUS' : 'NEUTRAL'}
                            dot={false}
                          />
                        )}
                      </div>
                      {item.description && (
                        <p className="mt-1 max-w-[280px] text-[11px] leading-snug text-slate-500">{item.description}</p>
                      )}
                    </td>
                    <td className="whitespace-nowrap font-mono text-xs">
                      {jobNum ? (
                        <button
                          type="button"
                          onClick={() => navigate(`/${item.media_type.toLowerCase()}?job=${jobNum}`)}
                          className="text-cyan-300 hover:text-cyan-200"
                        >
                          {item.job_id}
                        </button>
                      ) : '—'}
                    </td>
                    <td>{item.media_type}</td>
                    <td className="whitespace-nowrap font-mono text-xs text-slate-400">{evidenceTime(item)}</td>
                    <td className="whitespace-nowrap font-mono text-xs">{formatScore(item.score)}</td>
                    <td>
                      {item.metadata?.classification ? (
                        <Badge value={String(item.metadata.classification)} />
                      ) : (
                        <span className="text-xs text-slate-600">—</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap font-mono text-[11px] text-slate-500">{formatDateTime(item.created_at)}</td>
                    <td className="whitespace-nowrap text-right">
                      {item.artifact_url && (
                        <Button
                          size="sm"
                          variant="secondary"
                          icon={Eye}
                          onClick={() =>
                            setPreview({
                              url: resolveMediaUrl(item.artifact_url) ?? '',
                              alt: `${prettyLabel(item.type)} artifact for ${item.job_id ?? 'job'}`,
                            })
                          }
                        >
                          Preview
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {preview && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-4" role="dialog" aria-modal="true" aria-label="Evidence image preview">
          <button type="button" aria-label="Close preview" className="absolute inset-0 cursor-default" onClick={() => setPreview(null)} />
          <div className="relative z-10 w-full max-w-4xl overflow-hidden rounded border border-slate-700 bg-ink-900">
            <div className="flex items-center justify-between gap-3 border-b border-slate-800 px-3 py-2">
              <p className="text-xs font-medium text-slate-100">{preview.alt}</p>
              <button type="button" onClick={() => setPreview(null)} className="rounded-sm p-1 text-slate-400 hover:bg-ink-800 hover:text-white" aria-label="Close preview">
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <div className="max-h-[78vh] overflow-auto bg-ink-950 p-3">
              {preview.url ? (
                <img src={preview.url} alt={preview.alt} className="mx-auto block h-auto max-h-[74vh] w-auto max-w-full object-contain" />
              ) : (
                <p className="py-6 text-center text-xs text-slate-500">This evidence link is not available. Refresh the list to request new signed links.</p>
              )}
            </div>
            <p className="border-t border-slate-800 px-3 py-2 text-[11px] text-slate-500">
              Raw stored evidence artifact. Visualizations are review aids, not proof of manipulation.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
