import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight, Eye, FileSearch, RefreshCw, X } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Field, LoadingPanel, PageHeader } from '../components/ui';
import { api, errorMessage } from '../services/api';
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

  const artifactCount = items.filter((item) => item.has_artifact).length;
  const imageCount = items.filter((item) => item.artifact_url).length;

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Records"
        title="Evidence explorer"
        description="Review saved evidence items and private artifacts from your analyses. Artifact links are short-lived signed URLs; refresh the page or use Refresh links to renew them."
        actions={
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        }
      />

      {jobFilter && (
        <Alert tone="info" title={`Filtered to analysis job #${jobFilter}`} actions={<Button size="sm" variant="secondary" onClick={() => setSearchParams({})}>Show all evidence</Button>}>
          Showing evidence attached only to this job. Clear the filter to see evidence from every analysis in your account.
        </Alert>
      )}

      <Card>
        <CardHeader
          kicker="Evidence register"
          title={`${items.length} item${items.length === 1 ? '' : 's'}`}
          icon={FileSearch}
          description={`${artifactCount} stored artifact${artifactCount === 1 ? '' : 's'} · ${imageCount} previewable image${imageCount === 1 ? '' : 's'}. Evidence metadata stays available after signed image links expire.`}
        />
        <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Pipeline" htmlFor="evidence-media">
            <select id="evidence-media" className="select" value={mediaType} onChange={(event) => setMediaType(event.target.value)}>
              <option value="">All pipelines</option>
              <option value="AUDIO">Audio</option>
              <option value="VIDEO">Video</option>
            </select>
          </Field>
          <Field label="Evidence type" htmlFor="evidence-type">
            <select id="evidence-type" className="select" value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">All evidence types</option>
              {EVIDENCE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {prettyLabel(t)}
                </option>
              ))}
            </select>
          </Field>
          <div className="flex items-end">
            <Button
              variant="ghost"
              className="w-full sm:w-auto"
              disabled={!mediaType && !type}
              onClick={() => {
                setMediaType('');
                setType('');
              }}
            >
              Clear type filters
            </Button>
          </div>
        </div>
      </Card>

      {error && (
        <Alert tone="danger" title="Could not load evidence">
          {error}
        </Alert>
      )}

      {loading && items.length === 0 ? (
        <LoadingPanel label="Loading evidence items…" />
      ) : items.length === 0 ? (
        <EmptyState
          icon={FileSearch}
          title="No evidence items found"
          description={
            jobFilter || mediaType || type
              ? 'No evidence matches the active filters. Clear the filters or run an analysis to generate evidence.'
              : 'Evidence appears after an audio or video analysis completes. Each item records what was found, where it occurred, and how the model scored it.'
          }
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button size="sm" onClick={() => navigate('/audio')}>
                Analyze audio
              </Button>
              <Button size="sm" variant="secondary" onClick={() => navigate('/video')}>
                Analyze video
              </Button>
            </div>
          }
        />
      ) : (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((item) => {
            const jobNum = numericJobId(item.job_id);
            const metadata = item.metadata || {};
            const metaEntries = Object.entries(metadata)
              .filter(([, value]) => value !== null && value !== undefined && typeof value !== 'object')
              .slice(0, 4);
            return (
              <Card key={item.id} className="flex flex-col overflow-hidden">
                {item.artifact_url ? (
                  <button
                    type="button"
                    onClick={() => setPreview({ url: item.artifact_url as string, alt: `${prettyLabel(item.type)} artifact for ${item.job_id ?? 'job'}` })}
                    className="group relative block aspect-video w-full overflow-hidden border-b border-slate-800 bg-ink-950"
                    aria-label="Open evidence image preview"
                  >
                    <img
                      src={item.artifact_url}
                      alt={`${prettyLabel(item.type)} artifact for ${item.job_id ?? 'analysis'}`}
                      className="h-full w-full object-contain transition group-hover:scale-[1.02]"
                    />
                    <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-md border border-slate-700 bg-ink-950/85 px-2 py-1 font-mono text-[10px] text-slate-200">
                      <Eye className="h-3 w-3" aria-hidden /> Preview
                    </span>
                  </button>
                ) : (
                  <div className="flex aspect-[16/6] items-center justify-center border-b border-slate-800 bg-ink-950/40 text-slate-600">
                    <FileSearch className="h-7 w-7" aria-hidden />
                  </div>
                )}
                <div className="flex flex-1 flex-col p-4">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge value={item.type} tone={item.type === 'TEMPORAL_INCONSISTENCY' ? 'REVIEW' : 'CYAN'} dot={false} />
                    {item.label && <Badge value={item.label} tone={item.label === 'VISUALIZATION' ? 'NEUTRAL' : undefined} dot={false} />}
                    <Badge value={item.media_type} tone={item.media_type === 'AUDIO' ? 'CYAN' : 'VIOLET'} />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-slate-400">
                    {item.job_id && <span className="text-cyan-200">{item.job_id}</span>}
                    {item.start_seconds != null && <span>t = {formatSeconds(item.start_seconds)}</span>}
                    {item.frame_index != null && <span>frame {item.frame_index}</span>}
                    {item.score != null && <span className="text-slate-200">score {formatScore(item.score)}</span>}
                  </div>
                  <p className="mt-2 flex-1 text-xs leading-relaxed text-slate-400">{item.description ?? 'No description recorded.'}</p>
                  {metaEntries.length > 0 && (
                    <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2">
                      {metaEntries.map(([key, value]) => (
                        <div key={key} className="min-w-0">
                          <dt className="font-mono text-[9px] uppercase tracking-wider text-slate-600">{key}</dt>
                          <dd className="truncate font-mono text-[10px] text-slate-300" title={String(value)}>
                            {String(value)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  )}
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/70 pt-3">
                    <span className="font-mono text-[10px] text-slate-600">{formatDateTime(item.created_at)}</span>
                    {jobNum && (
                      <button
                        type="button"
                        onClick={() => navigate(`/${item.media_type.toLowerCase()}?job=${jobNum}`)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300 hover:text-cyan-200"
                      >
                        Open analysis <ArrowRight className="h-3 w-3" aria-hidden />
                      </button>
                    )}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {preview && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Evidence image preview">
          <button type="button" aria-label="Close preview" className="absolute inset-0 cursor-default" onClick={() => setPreview(null)} />
          <div className="relative z-10 w-full max-w-4xl overflow-hidden rounded-2xl border border-slate-700 bg-ink-900 shadow-2xl">
            <div className="flex items-center justify-between gap-3 border-b border-slate-800 px-4 py-3">
              <p className="text-sm font-medium text-slate-100">{preview.alt}</p>
              <button type="button" onClick={() => setPreview(null)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white" aria-label="Close preview">
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <div className="max-h-[78vh] overflow-auto bg-ink-950 p-3">
              <img src={preview.url} alt={preview.alt} className="mx-auto max-h-[74vh] w-auto rounded-lg object-contain" />
            </div>
            <p className="border-t border-slate-800 px-4 py-2 text-[11px] text-slate-500">
              Raw stored evidence artifact. Visualizations and montages are review aids, not proof of manipulation.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
