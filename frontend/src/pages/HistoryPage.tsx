import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, ChevronLeft, ChevronRight, FileSearch, History, RefreshCw } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Field, LoadingPanel, PageHeader } from '../components/ui';
import { api, errorMessage } from '../services/api';
import type { JobSummary } from '../types';
import { formatDateTime, formatMs, formatScore } from '../utils/format';

const PAGE_SIZE = 12;

export function HistoryPage() {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mediaType, setMediaType] = useState('');
  const [status, setStatus] = useState('');
  const [classification, setClassification] = useState('');
  const [page, setPage] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      params.set('limit', String(PAGE_SIZE));
      params.set('offset', String(page * PAGE_SIZE));
      if (mediaType) params.set('media_type', mediaType);
      if (status) params.set('status', status);
      if (classification) params.set('classification', classification);
      const res = await api.get<{ items: JobSummary[]; total: number }>(`/analysis/history?${params.toString()}`);
      setJobs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, mediaType, status, classification]);

  useEffect(() => {
    void load();
  }, [load]);

  const updateFilter = (setter: (value: string) => void, value: string) => {
    setter(value);
    setPage(0);
  };

  const clearFilters = () => {
    setMediaType('');
    setStatus('');
    setClassification('');
    setPage(0);
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const hasFilters = Boolean(mediaType || status || classification);

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Records"
        title="Investigation history"
        description="All analysis jobs owned by your account. Filter by pipeline, job state or independent classification, then open the original analysis or its report."
        actions={
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        }
      />

      <Card>
        <CardHeader kicker="Query" title="Filters" icon={FileSearch} description="Filters apply to your own jobs only. Audio and video classifications remain separate." />
        <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Pipeline" htmlFor="filter-media">
            <select id="filter-media" className="select" value={mediaType} onChange={(event) => updateFilter(setMediaType, event.target.value)}>
              <option value="">All pipelines</option>
              <option value="AUDIO">Audio</option>
              <option value="VIDEO">Video</option>
            </select>
          </Field>
          <Field label="Job status" htmlFor="filter-status">
            <select id="filter-status" className="select" value={status} onChange={(event) => updateFilter(setStatus, event.target.value)}>
              <option value="">All statuses</option>
              <option value="QUEUED">Queued</option>
              <option value="RUNNING">Running</option>
              <option value="COMPLETED">Completed</option>
              <option value="FAILED">Failed</option>
            </select>
          </Field>
          <Field label="Independent classification" htmlFor="filter-class">
            <select id="filter-class" className="select" value={classification} onChange={(event) => updateFilter(setClassification, event.target.value)}>
              <option value="">All classifications</option>
              <option value="GENUINE">Genuine</option>
              <option value="INCONCLUSIVE">Inconclusive</option>
              <option value="SUSPICIOUS">Suspicious</option>
              <option value="ERROR">Error</option>
            </select>
          </Field>
          <div className="flex items-end">
            <Button variant="ghost" onClick={clearFilters} disabled={!hasFilters} className="w-full sm:w-auto">
              Clear filters
            </Button>
          </div>
        </div>
      </Card>

      {error && (
        <Alert tone="danger" title="Could not load investigation history">
          {error}
        </Alert>
      )}

      <Card>
        <CardHeader
          kicker="Job register"
          title={`${total} job${total === 1 ? '' : 's'}`}
          icon={History}
          description={`Showing page ${page + 1} of ${totalPages}.`}
        />
        {loading && jobs.length === 0 ? (
          <div className="p-5">
            <LoadingPanel label="Loading analysis jobs…" />
          </div>
        ) : jobs.length === 0 ? (
          <div className="p-5">
            <EmptyState
              icon={History}
              title={hasFilters ? 'No jobs match these filters' : 'No analysis jobs yet'}
              description={
                hasFilters
                  ? 'Try a wider filter or clear all filters to see every job.'
                  : 'Analyze an audio recording or a video clip. Completed and failed jobs will be listed here.'
              }
              action={
                hasFilters ? (
                  <Button size="sm" variant="secondary" onClick={clearFilters}>
                    Clear filters
                  </Button>
                ) : (
                  <div className="flex flex-wrap justify-center gap-2">
                    <Button size="sm" onClick={() => navigate('/audio')}>
                      Analyze audio
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => navigate('/video')}>
                      Analyze video
                    </Button>
                  </div>
                )
              }
            />
          </div>
        ) : (
          <>
            <div className="table-shell m-4 border-0">
              <table className="data-table min-w-[1040px]">
                <thead>
                  <tr>
                    <th>Job</th>
                    <th>File</th>
                    <th>Pipeline</th>
                    <th>Status</th>
                    <th>Classification</th>
                    <th>Score</th>
                    <th>Processing</th>
                    <th>Completed</th>
                    <th>Report</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <tr key={job.id}>
                      <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{job.job_id}</td>
                      <td className="max-w-[210px] truncate" title={job.original_filename ?? ''}>
                        {job.original_filename ?? '—'}
                      </td>
                      <td>
                        <Badge value={job.media_type} tone={job.media_type === 'AUDIO' ? 'CYAN' : 'VIOLET'} />
                      </td>
                      <td>
                        <Badge value={job.status} />
                      </td>
                      <td>
                        {job.classification ? (
                          <Badge value={job.classification} />
                        ) : job.status === 'FAILED' ? (
                          <span className="text-xs text-rose-300" title={job.error_message ?? ''}>
                            {job.error_message ? job.error_message.slice(0, 48) : 'Failed'}
                          </span>
                        ) : (
                          <span className="text-xs text-slate-500">Pending</span>
                        )}
                      </td>
                      <td className="font-mono text-xs">{formatScore(job.score)}</td>
                      <td className="whitespace-nowrap font-mono text-xs text-slate-400">{formatMs(job.processing_ms)}</td>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(job.completed_at ?? job.created_at)}</td>
                      <td>
                        {job.report_id ? (
                          <Link to={`/reports/${job.report_id}`} className="inline-flex items-center gap-1 font-mono text-[11px] text-cyan-300 hover:text-cyan-200">
                            {job.report_id} <ArrowRight className="h-3 w-3" aria-hidden />
                          </Link>
                        ) : (
                          <span className="text-xs text-slate-600">—</span>
                        )}
                      </td>
                      <td className="text-right">
                        <Button size="sm" variant="secondary" onClick={() => navigate(`/${job.media_type.toLowerCase()}?job=${job.id}`)}>
                          Open analysis
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/70 px-5 py-3">
              <p className="font-mono text-[11px] text-slate-500">
                {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total}
              </p>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="secondary" icon={ChevronLeft} disabled={page === 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}>
                  Previous
                </Button>
                <span className="font-mono text-[11px] text-slate-400">
                  {page + 1} / {totalPages}
                </span>
                <Button size="sm" variant="secondary" disabled={page + 1 >= totalPages || loading} onClick={() => setPage((p) => p + 1)}>
                  Next <ChevronRight className="h-4 w-4" aria-hidden />
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
