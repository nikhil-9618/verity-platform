import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Mic, RefreshCw, Video } from 'lucide-react';
import { api, errorMessage } from '../services/api';
import type { AnalysisSummary, JobSummary, ModelsPayload, VerificationSessionSummary } from '../types';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, LoadingPanel, PageHeader } from '../components/ui';
import { formatDateTime, formatScore } from '../utils/format';
import { InvestigationHistory } from './HistoryPage';

export function DashboardPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [showHistory, setShowHistory] = useState(searchParams.get('history') === '1');
  const [summary, setSummary] = useState<AnalysisSummary | null>(null);
  const [models, setModels] = useState<ModelsPayload | null>(null);
  const [suspicious, setSuspicious] = useState<JobSummary[]>([]);
  const [pendingVerification, setPendingVerification] = useState(0);
  const [modelsCheckedAt, setModelsCheckedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [summaryRes, modelsRes, suspiciousRes, sessionsRes] = await Promise.allSettled([
        api.get<AnalysisSummary>('/analysis/summary'),
        api.get<ModelsPayload>('/models'),
        api.get<{ items: JobSummary[]; total: number }>('/analysis/history?classification=SUSPICIOUS&limit=20'),
        api.get<{ items: VerificationSessionSummary[] }>('/verification/sessions'),
      ]);
      if (summaryRes.status === 'rejected') throw summaryRes.reason;
      if (modelsRes.status === 'rejected') throw modelsRes.reason;
      setSummary(summaryRes.value);
      setModels(modelsRes.value);
      setModelsCheckedAt(new Date().toISOString());
      setSuspicious(suspiciousRes.status === 'fulfilled' ? suspiciousRes.value.items : []);
      setPendingVerification(
        sessionsRes.status === 'fulfilled'
          ? sessionsRes.value.items.filter((item) => item.status === 'PENDING').length
          : 0,
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const suspiciousCount = (summary?.suspicious_findings.audio ?? 0) + (summary?.suspicious_findings.video ?? 0);
  const allModels = models
    ? [
        ...models.audio.map((entry) => ({ ...entry, media: 'Audio' })),
        ...models.video.map((entry) => ({ ...entry, media: 'Video' })),
      ]
    : [];
  const recentSuspicious = suspicious.filter((job) => {
    const timestamp = new Date(job.completed_at ?? job.created_at).getTime();
    return Number.isFinite(timestamp) && timestamp >= Date.now() - 24 * 60 * 60 * 1000;
  });

  const openJob = (job: JobSummary) => {
    navigate(job.media_type === 'AUDIO' ? `/audio?job=${job.id}` : `/video?job=${job.id}`);
  };

  if (loading && !summary) return <LoadingPanel label="Loading overview…" />;

  return (
    <div className="space-y-4">
      <PageHeader
        kicker="Overview"
        title="Dashboard"
        actions={
          <>
            <Button variant="secondary" icon={RefreshCw} size="sm" onClick={() => void load()} loading={loading}>
              Refresh
            </Button>
            <Button icon={Mic} size="sm" onClick={() => navigate('/audio')}>
              Analyze audio
            </Button>
            <Button icon={Video} size="sm" onClick={() => navigate('/video')}>
              Analyze video
            </Button>
          </>
        }
      />

      {error && (
        <Alert tone="danger" title="Could not load the overview">
          {error}
        </Alert>
      )}

      {summary && (
        <p className="border-y border-slate-800 py-2 font-mono text-xs text-slate-300">
          {summary.total_analyses} analyses · {suspiciousCount} suspicious · {pendingVerification} pending verification · {allModels.length} models
          {' '}· avg processing {summary.processing.average_ms != null ? `${(summary.processing.average_ms / 1000).toFixed(2)} s` : '—'}
        </p>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_280px]">
        <div className="min-w-0 space-y-4">
          <Card>
            <CardHeader
              kicker="Most recent suspicious findings · last 24h"
              title="Suspicious segments and videos"
            />
            {recentSuspicious.length === 0 ? (
              <p className="px-4 py-3 text-xs text-slate-500">No suspicious findings in the last 24 hours.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="data-table min-w-[700px]">
                  <thead>
                    <tr>
                      <th>Job</th>
                      <th>File</th>
                      <th>Pipeline</th>
                      <th>Classification</th>
                      <th>Score</th>
                      <th>Completed</th>
                      <th className="text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentSuspicious.map((job) => (
                      <tr key={job.id}>
                        <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{job.job_id}</td>
                        <td className="max-w-[240px] truncate" title={job.original_filename ?? ''}>
                          {job.original_filename ?? '—'}
                        </td>
                        <td>{job.media_type}</td>
                        <td>
                          <Badge value={job.classification ?? 'UNKNOWN'} />
                        </td>
                        <td className="font-mono text-xs">{formatScore(job.score)}</td>
                        <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                          {formatDateTime(job.completed_at ?? job.created_at)}
                        </td>
                        <td className="text-right">
                          <Button size="sm" variant="secondary" onClick={() => openJob(job)}>
                            Open
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {showHistory ? (
            <Card>
              <CardHeader
                kicker="All investigations"
                title="Investigation history"
                description="All analysis jobs owned by your account. Filter by date, media type, job state, classification or report status."
              />
              <div className="p-3">
                <InvestigationHistory onClose={() => setShowHistory(false)} />
              </div>
            </Card>
          ) : (
            <Card>
              <CardHeader
                kicker="Recent investigations"
                title="Analysis jobs"
                actions={
                  <button
                    type="button"
                    onClick={() => setShowHistory(true)}
                    className="text-xs font-medium text-cyan-300 hover:text-cyan-200"
                  >
                    View all →
                  </button>
                }
              />
              {!summary || summary.recent.length === 0 ? (
                <EmptyState title="No investigations yet" description="Upload audio or video to begin." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="data-table min-w-[700px]">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Type</th>
                        <th>File</th>
                        <th>Status</th>
                        <th>Classification</th>
                        <th>Score</th>
                        <th>Timestamp</th>
                        <th className="text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.recent.map((job) => (
                        <tr key={job.id}>
                          <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{job.job_id}</td>
                          <td>{job.media_type}</td>
                          <td className="max-w-[240px] truncate" title={job.original_filename ?? ''}>
                            {job.original_filename ?? '—'}
                          </td>
                          <td>
                            <Badge value={job.status} />
                          </td>
                          <td>{job.classification ? <Badge value={job.classification} /> : <span className="text-xs text-slate-600">—</span>}</td>
                          <td className="font-mono text-xs">{formatScore(job.score)}</td>
                          <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                            {formatDateTime(job.completed_at ?? job.created_at)}
                          </td>
                          <td className="text-right">
                            <Button size="sm" variant="secondary" onClick={() => openJob(job)}>
                              Open
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}
        </div>

        <aside className="min-w-0 space-y-4">
          <Card>
            <CardHeader kicker="Model status" title={`${allModels.length} models`} />
            <div className="divide-y divide-slate-800">
              {allModels.map((item) => {
                const ready = item.weights_present !== false;
                return (
                  <div key={`${item.media}-${item.architecture}`} className="px-3 py-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-slate-200">{item.media} · {item.architecture}</span>
                      <Badge value={ready ? 'READY' : 'MISSING'} tone={ready ? 'GENUINE' : 'SUSPICIOUS'} />
                    </div>
                    <p className="mt-1 break-all font-mono text-[11px] text-slate-400">
                      {item.model_version ?? 'No version recorded'}
                    </p>
                    {item.threshold_high != null && (
                      <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                        threshold {formatScore(item.threshold_low)} / {formatScore(item.threshold_high)}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="border-t border-slate-800 px-3 py-2.5 text-[11px] text-slate-500">
              <p className="font-mono">Last checked: {modelsCheckedAt ? formatDateTime(modelsCheckedAt) : '—'}</p>
              <p className="mt-1">
                Development calibrations. Findings support review and are not proof.{' '}
                <Link to="/settings?tab=models" className="text-cyan-300 hover:text-cyan-200">
                  Model performance
                </Link>
              </p>
            </div>
          </Card>
        </aside>
      </div>
    </div>
  );
}
