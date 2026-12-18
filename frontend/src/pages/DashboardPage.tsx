import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  BarChart3,
  Clock,
  Mic,
  RefreshCw,
  ShieldAlert,
  Video,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, errorMessage } from '../services/api';
import type { AnalysisSummary, JobSummary, ModelsPayload } from '../types';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, LoadingPanel, PageHeader, Spinner } from '../components/ui';
import { formatDateTime, formatMs, formatScore } from '../utils/format';

const CLASS_ORDER = ['GENUINE', 'INCONCLUSIVE', 'SUSPICIOUS', 'ERROR'];

export function DashboardPage() {
  const navigate = useNavigate();
  const [summary, setSummary] = useState<AnalysisSummary | null>(null);
  const [models, setModels] = useState<ModelsPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [summaryData, modelsData] = await Promise.all([
        api.get<AnalysisSummary>('/analysis/summary'),
        api.get<ModelsPayload>('/models'),
      ]);
      setSummary(summaryData);
      setModels(modelsData);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const audioModel = models?.audio.find((m) => m.architecture === (summary?.defaults.audio_model ?? models.defaults.audio));
  const videoModel = models?.video.find((m) => m.architecture === (summary?.defaults.video_model ?? models.defaults.video));

  const chartData = CLASS_ORDER.map((key) => ({
    name: key.charAt(0) + key.slice(1).toLowerCase(),
    Audio: summary?.audio_classifications[key] ?? 0,
    Video: summary?.video_classifications[key] ?? 0,
  }));

  const openJob = (job: JobSummary) => {
    navigate(job.media_type === 'AUDIO' ? `/audio?job=${job.id}` : `/video?job=${job.id}`);
  };

  if (loading && !summary) return <LoadingPanel label="Loading your investigation overview…" />;

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Operating picture"
        title="Security overview"
        description="Separate views of audio authenticity, video authenticity and communication verification. Each pipeline keeps its own score, evidence and limitations."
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

      <Alert tone="warning" title="Development calibration models are active">
        The default audio model is a pretrained ASVspoof 2019 LA checkpoint calibrated locally. The default video model was
        trained on a single-identity development corpus. Findings support analyst review; they are not proof of manipulation
        or of authenticity.{' '}
        <Link to="/models" className="font-medium text-amber-100 underline decoration-amber-300/50 underline-offset-2 hover:text-white">
          Inspect measured performance and limitations
        </Link>
        .
      </Alert>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Key indicators">
        <Card className="p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="kicker">Analyses completed</p>
              <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-white">{summary?.total_analyses ?? 0}</p>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/25 bg-cyan-500/10 text-cyan-300">
              <Activity className="h-4 w-4" aria-hidden />
            </div>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Audio {summary?.by_media_type.AUDIO ?? 0} · Video {summary?.by_media_type.VIDEO ?? 0} · Completed{' '}
            {summary?.by_status.COMPLETED ?? 0}
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="kicker">Audio · suspicious</p>
              <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-rose-300">{summary?.audio_classifications.SUSPICIOUS ?? 0}</p>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-rose-500/25 bg-rose-500/10 text-rose-300">
              <Mic className="h-4 w-4" aria-hidden />
            </div>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Inconclusive {summary?.audio_classifications.INCONCLUSIVE ?? 0} · Genuine {summary?.audio_classifications.GENUINE ?? 0}
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="kicker">Video · suspicious</p>
              <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-rose-300">{summary?.video_classifications.SUSPICIOUS ?? 0}</p>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-rose-500/25 bg-rose-500/10 text-rose-300">
              <Video className="h-4 w-4" aria-hidden />
            </div>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Inconclusive {summary?.video_classifications.INCONCLUSIVE ?? 0} · Genuine {summary?.video_classifications.GENUINE ?? 0}
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="kicker">Average processing</p>
              <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-white">{formatMs(summary?.processing.average_ms)}</p>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-800/60 text-slate-300">
              <Clock className="h-4 w-4" aria-hidden />
            </div>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Across {summary?.processing.completed_with_timing ?? 0} timed jobs on this server
          </p>
        </Card>
      </section>

      <section className="grid gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            kicker="Independent findings"
            title="Classification counts by pipeline"
            description="Audio and video counts sit side by side for comparison only. They are never combined into a single authenticity score."
            icon={BarChart3}
          />
          <div className="p-4">
            {summary && summary.total_analyses === 0 ? (
              <EmptyState
                icon={BarChart3}
                title="No analyses yet"
                description="Upload an audio or video file to start an independent analysis. Counts will appear here after the first job finishes."
                action={
                  <div className="flex flex-wrap justify-center gap-2">
                    <Button size="sm" icon={Mic} onClick={() => navigate('/audio')}>
                      Analyze audio
                    </Button>
                    <Button size="sm" variant="secondary" icon={Video} onClick={() => navigate('/video')}>
                      Analyze video
                    </Button>
                  </div>
                }
              />
            ) : (
              <div className="h-[250px] w-full" role="img" aria-label="Bar chart of audio and video classification counts">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }} barGap={4}>
                    <CartesianGrid stroke="rgba(148,163,184,0.10)" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: '#94A3B8', fontSize: 11 }} axisLine={{ stroke: '#334155' }} tickLine={false} />
                    <YAxis allowDecimals={false} tick={{ fill: '#64748B', fontSize: 10, fontFamily: 'ui-monospace, monospace' }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{ background: '#0A101D', border: '1px solid #1E293B', borderRadius: 10, fontSize: 12 }}
                      cursor={{ fill: 'rgba(148,163,184,0.06)' }}
                    />
                    <Legend wrapperStyle={{ fontSize: 11, color: '#94A3B8' }} />
                    <Bar dataKey="Audio" fill="#22D3EE" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="Video" fill="#A78BFA" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            kicker="Model registry"
            title="Default pipelines"
            description="Selected by server configuration. Status is shown exactly as recorded in model metadata."
            icon={ShieldAlert}
          />
          <div className="space-y-3 p-4">
            {[
              { label: 'Audio default', entry: audioModel, fallback: summary?.defaults.audio_model ?? '—' },
              { label: 'Video default', entry: videoModel, fallback: summary?.defaults.video_model ?? '—' },
            ].map((item) => (
              <div key={item.label} className="panel-soft p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="kicker">{item.label}</p>
                  <Badge value={item.entry?.status ?? 'UNKNOWN'} label={item.entry?.status ?? 'Unavailable'} />
                </div>
                <p className="mt-2 font-mono text-sm text-slate-100">{item.entry?.architecture ?? item.fallback}</p>
                <p className="mt-0.5 font-mono text-[11px] text-slate-500">{item.entry?.model_version ?? 'No model version recorded'}</p>
                <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-slate-400">{item.entry?.dataset ?? models?.datasets ? (item.entry?.dataset ?? 'Dataset information not available.') : ''}</p>
              </div>
            ))}
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs text-slate-500">Independent checkpoints and thresholds</span>
              <Link to="/models" className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">
                Details <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            </div>
          </div>
        </Card>
      </section>

      <section>
        <Card>
          <CardHeader
            kicker="Recent activity"
            title="Latest analysis jobs"
            description="Open a job to see its independent result, evidence and limitations."
            icon={Clock}
            actions={
              <Link to="/history" className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">
                Full history <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            }
          />
          {!summary || summary.recent.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={Activity}
                title="No analysis jobs yet"
                description="Start with an audio recording or a video clip. Jobs are private to your account."
              />
            </div>
          ) : (
            <div className="table-shell m-4 border-0">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Job</th>
                    <th>File</th>
                    <th>Pipeline</th>
                    <th>Status</th>
                    <th>Independent classification</th>
                    <th>Score</th>
                    <th>Completed</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.recent.map((job) => (
                    <tr key={job.id}>
                      <td className="font-mono text-xs text-cyan-200">{job.job_id}</td>
                      <td className="max-w-[220px] truncate" title={job.original_filename ?? ''}>
                        {job.original_filename ?? '—'}
                      </td>
                      <td>
                        <Badge value={job.media_type} tone={job.media_type === 'AUDIO' ? 'CYAN' : 'VIOLET'} />
                      </td>
                      <td>
                        <Badge value={job.status} />
                      </td>
                      <td>
                        {job.classification ? <Badge value={job.classification} /> : <span className="text-xs text-slate-500">—</span>}
                      </td>
                      <td className="font-mono text-xs">{formatScore(job.score)}</td>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(job.completed_at ?? job.created_at)}</td>
                      <td className="text-right">
                        <Button size="sm" variant="secondary" onClick={() => openJob(job)} disabled={job.status !== 'COMPLETED' && job.status !== 'FAILED' && job.status !== 'RUNNING' && job.status !== 'QUEUED'}>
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
      </section>
    </div>
  );
}
