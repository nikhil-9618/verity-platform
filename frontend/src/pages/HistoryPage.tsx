import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react';
import { Alert, Badge, Button, EmptyState, LoadingPanel, PageHeader } from '../components/ui';
import { api, errorMessage } from '../services/api';
import type { JobSummary } from '../types';
import { formatDateTime, formatMs, formatScore } from '../utils/format';

const PAGE_SIZE = 12;

type SortKey = 'job_id' | 'original_filename' | 'media_type' | 'status' | 'classification' | 'score' | 'processing_ms' | 'completed_at';

function sortValue(job: JobSummary, key: SortKey): string | number | null {
  if (key === 'job_id') return job.job_id;
  if (key === 'original_filename') return job.original_filename ?? '';
  if (key === 'media_type') return job.media_type;
  if (key === 'status') return job.status;
  if (key === 'classification') return job.classification ?? '';
  if (key === 'score') return job.score;
  if (key === 'processing_ms') return job.processing_ms;
  return job.completed_at ?? job.created_at;
}

export function InvestigationHistory({ onClose }: { onClose?: () => void } = {}) {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mediaType, setMediaType] = useState('');
  const [status, setStatus] = useState('');
  const [classification, setClassification] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [hasReport, setHasReport] = useState('');
  const [page, setPage] = useState(0);
  const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'completed_at', dir: 'desc' });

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
      if (dateFrom) params.set('date_from', dateFrom);
      if (dateTo) params.set('date_to', dateTo);
      if (hasReport) params.set('has_report', hasReport);
      const res = await api.get<{ items: JobSummary[]; total: number }>(`/analysis/history?${params.toString()}`);
      setJobs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, mediaType, status, classification, dateFrom, dateTo, hasReport]);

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
    setDateFrom('');
    setDateTo('');
    setHasReport('');
    setPage(0);
  };

  const sortedJobs = useMemo(() => {
    const copy = [...jobs];
    copy.sort((a, b) => {
      const av = sortValue(a, sort.key);
      const bv = sortValue(b, sort.key);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      const result = typeof av === 'number' && typeof bv === 'number' ? av - bv : String(av).localeCompare(String(bv));
      return sort.dir === 'asc' ? result : -result;
    });
    return copy;
  }, [jobs, sort]);

  const toggleSort = (key: SortKey) => {
    setSort((prev) => (prev.key === key ? { key, dir: prev.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'asc' }));
  };

  const sortHeader = (key: SortKey, label: string) => {
    const active = sort.key === key;
    return (
      <th aria-sort={active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
        <button type="button" onClick={() => toggleSort(key)} className="inline-flex items-center gap-1 uppercase hover:text-slate-200">
          {label}
          <span className="font-mono text-[9px] text-slate-600">{active ? (sort.dir === 'asc' ? 'asc' : 'desc') : '↕'}</span>
        </button>
      </th>
    );
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const hasFilters = Boolean(mediaType || status || classification || dateFrom || dateTo || hasReport);

  return (
    <div className="space-y-3">
      {!onClose && (
        <PageHeader
          kicker="Records"
          title="Investigation history"
          actions={
            <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
              Refresh
            </Button>
          }
        />
      )}

      <div className="flex flex-wrap items-end gap-2 border-y border-slate-800 py-2">
        <div>
          <label htmlFor="filter-media" className="field-label">Media type</label>
          <select id="filter-media" className="select w-32" value={mediaType} onChange={(event) => updateFilter(setMediaType, event.target.value)}>
            <option value="">All</option>
            <option value="AUDIO">Audio</option>
            <option value="VIDEO">Video</option>
          </select>
        </div>
        <div>
          <label htmlFor="filter-status" className="field-label">Job status</label>
          <select id="filter-status" className="select w-32" value={status} onChange={(event) => updateFilter(setStatus, event.target.value)}>
            <option value="">All</option>
            <option value="QUEUED">Queued</option>
            <option value="RUNNING">Running</option>
            <option value="COMPLETED">Completed</option>
            <option value="FAILED">Failed</option>
          </select>
        </div>
        <div>
          <label htmlFor="filter-class" className="field-label">Classification</label>
          <select id="filter-class" className="select w-36" value={classification} onChange={(event) => updateFilter(setClassification, event.target.value)}>
            <option value="">All</option>
            <option value="GENUINE">Genuine</option>
            <option value="INCONCLUSIVE">Inconclusive</option>
            <option value="SUSPICIOUS">Suspicious</option>
            <option value="ERROR">Error</option>
          </select>
        </div>
        <div>
          <label htmlFor="filter-from" className="field-label">From date</label>
          <input id="filter-from" type="date" className="input w-36" value={dateFrom} onChange={(event) => updateFilter(setDateFrom, event.target.value)} />
        </div>
        <div>
          <label htmlFor="filter-to" className="field-label">To date</label>
          <input id="filter-to" type="date" className="input w-36" value={dateTo} onChange={(event) => updateFilter(setDateTo, event.target.value)} />
        </div>
        <div>
          <label htmlFor="filter-report" className="field-label">Report status</label>
          <select id="filter-report" className="select w-36" value={hasReport} onChange={(event) => updateFilter(setHasReport, event.target.value)}>
            <option value="">All</option>
            <option value="true">With report</option>
            <option value="false">Without report</option>
          </select>
        </div>
        <Button variant="ghost" size="sm" onClick={clearFilters} disabled={!hasFilters}>
          Clear filters
        </Button>
        {onClose && (
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        )}
        {onClose && (
          <Button variant="ghost" size="sm" onClick={onClose}>
            Hide all
          </Button>
        )}
        <span className="ml-auto font-mono text-xs text-slate-500">{total} job{total === 1 ? '' : 's'}</span>
      </div>

      {error && (
        <Alert tone="danger" title="Could not load investigation history">
          {error}
        </Alert>
      )}

      {loading && jobs.length === 0 ? (
        <LoadingPanel label="Loading analysis jobs…" />
      ) : jobs.length === 0 ? (
        <EmptyState
          title={hasFilters ? 'No jobs match these filters' : 'No investigations yet'}
          description={hasFilters ? 'Clear the filters to see every job.' : 'Upload audio or video to begin.'}
          action={
            hasFilters ? (
              <Button size="sm" variant="secondary" onClick={clearFilters}>Clear filters</Button>
            ) : (
              <div className="flex justify-center gap-2">
                <Button size="sm" onClick={() => navigate('/audio')}>Analyze audio</Button>
                <Button size="sm" variant="secondary" onClick={() => navigate('/video')}>Analyze video</Button>
              </div>
            )
          }
        />
      ) : (
        <>
          <div className="overflow-x-auto border border-slate-800">
            <table className="data-table min-w-[1040px]">
              <thead>
                <tr>
                  {sortHeader('job_id', 'Job')}
                  {sortHeader('original_filename', 'File')}
                  {sortHeader('media_type', 'Type')}
                  {sortHeader('status', 'Status')}
                  {sortHeader('classification', 'Classification')}
                  {sortHeader('score', 'Score')}
                  {sortHeader('processing_ms', 'Processing')}
                  {sortHeader('completed_at', 'Completed')}
                  <th>Report</th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {sortedJobs.map((job) => (
                  <tr
                    key={job.id}
                    onClick={() => navigate(`/${job.media_type.toLowerCase()}?job=${job.id}`)}
                    className="cursor-pointer"
                  >
                    <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{job.job_id}</td>
                    <td className="max-w-[210px] truncate" title={job.original_filename ?? ''}>{job.original_filename ?? '—'}</td>
                    <td>{job.media_type}</td>
                    <td><Badge value={job.status} /></td>
                    <td>{job.classification ? <Badge value={job.classification} /> : <span className="text-xs text-slate-600">—</span>}</td>
                    <td className="font-mono text-xs">{formatScore(job.score)}</td>
                    <td className="font-mono text-xs text-slate-400">{formatMs(job.processing_ms)}</td>
                    <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">{formatDateTime(job.completed_at ?? job.created_at)}</td>
                    <td>
                      {job.report_id ? (
                        <Link
                          to={`/reports/${job.report_id}`}
                          onClick={(event) => event.stopPropagation()}
                          className="inline-flex items-center gap-1 font-mono text-[11px] text-cyan-300 hover:text-cyan-200"
                        >
                          {job.report_id} <ArrowRight className="h-3 w-3" aria-hidden />
                        </Link>
                      ) : (
                        <span className="text-xs text-slate-600">—</span>
                      )}
                    </td>
                    <td className="text-right">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={(event) => {
                          event.stopPropagation();
                          navigate(`/${job.media_type.toLowerCase()}?job=${job.id}`);
                        }}
                      >
                        Open
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-2">
            <p className="font-mono text-[11px] text-slate-500">
              {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total} · sorted in current page
            </p>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="secondary" icon={ChevronLeft} disabled={page === 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}>
                Previous
              </Button>
              <span className="font-mono text-[11px] text-slate-400">{page + 1} / {totalPages}</span>
              <Button size="sm" variant="secondary" disabled={page + 1 >= totalPages || loading} onClick={() => setPage((p) => p + 1)}>
                Next <ChevronRight className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
