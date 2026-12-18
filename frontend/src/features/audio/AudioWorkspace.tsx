import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  FileSearch,
  Info,
  ListChecks,
  Mic,
  Play,
  RefreshCw,
  ShieldAlert,
  Volume2,
} from 'lucide-react';
import { FileDropzone } from '../../components/FileDropzone';
import { Spectrogram } from '../../components/Spectrogram';
import { WaveformChart } from '../../components/charts';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  KeyValue,
  LoadingPanel,
  PageHeader,
  ScoreBar,
  Spinner,
} from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { useJobPolling } from '../../hooks/useJobPolling';
import { api, errorMessage } from '../../services/api';
import type { AnalysisJobDetail, MediaFile } from '../../types';
import { formatClock, formatDateTime, formatMs, formatScore, formatSeconds } from '../../utils/format';

const STEPS = [
  'Validate file type, extension and binary signature.',
  'Decode and resample to 16 kHz mono audio.',
  'Compute Log-Mel and MFCC summaries for review.',
  'Run windowed model inference with fixed windows.',
  'Apply validation-calibrated decision thresholds.',
  'Persist private evidence, signed links and a report.',
];

function isDevelopmentStatus(status?: string | null): boolean {
  if (!status) return true;
  return !['AVAILABLE', 'READY', 'PRODUCTION'].includes(status.toUpperCase());
}

function ModelStatusNote({ result }: { result: NonNullable<AnalysisJobDetail['audio_result']> }) {
  const dev = isDevelopmentStatus(result.model_status);
  return (
    <Alert
      tone={dev ? 'warning' : 'info'}
      title={dev ? `Model status: ${result.model_status ?? 'UNKNOWN'} — not production validated` : 'Model status: available'}
      className="mx-5 mt-5 mb-0"
    >
      <p>{result.model_status && result.model_status.includes('PRETRAINED') ? 'This checkpoint was pretrained on ASVspoof 2019 LA and calibrated on a small local development corpus. Cross-dataset performance is much weaker than in-domain benchmarks.' : 'This model was trained and calibrated on a small development corpus. It is not validated for operational decisions.'}</p>
      <p className="mt-1">
        Dataset: {result.dataset ? (result.dataset.endsWith('.') ? result.dataset : `${result.dataset}.`) : 'not recorded.'} {result.dataset_kind ? `(${result.dataset_kind.replace(/_/g, ' ')})` : ''}
      </p>
    </Alert>
  );
}

function ActiveJobPanel({ job }: { job: AnalysisJobDetail }) {
  return (
    <Card className="p-6">
      <div className="flex flex-col items-center gap-3 py-8 text-center">
        <Spinner className="h-7 w-7" />
        <h3 className="text-base font-semibold text-white">{job.status === 'QUEUED' ? 'Analysis queued' : 'Running audio analysis'}</h3>
        <p className="max-w-md text-xs leading-relaxed text-slate-400">
          {job.status === 'QUEUED'
            ? 'The job is waiting for a worker. Keep this page open; the status refreshes automatically.'
            : 'Decoding, windowing and scoring the recording on the CPU. This usually takes around 10–30 seconds.'}
        </p>
        <div className="mt-2 flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.16em] text-slate-500">
          <Badge value={job.status} />
          <span>{job.job_id}</span>
        </div>
      </div>
    </Card>
  );
}

function AudioResultView({
  job,
  result,
  onRefresh,
}: {
  job: AnalysisJobDetail;
  result: NonNullable<AnalysisJobDetail['audio_result']>;
  onRefresh: () => void;
}) {
  const navigate = useNavigate();
  const media = job.media ?? result.media;
  const suspiciousSegments = result.segments.filter((s) => s.classification === 'SUSPICIOUS');
  const spectrogramEvidence = result.evidence.find((e) => e.type === 'AUDIO_SPECTROGRAM' && e.artifact_url);
  const mfccMean = Array.isArray(result.features?.mfcc?.mean) ? (result.features.mfcc.mean as number[]).slice(0, 6) : [];
  const mfccStd = Array.isArray(result.features?.mfcc?.std) ? (result.features.mfcc.std as number[]).slice(0, 6) : [];

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          kicker="Independent audio finding"
          title="Audio authenticity result"
          description="This classification comes only from the audio pipeline. It is not merged with any video finding and does not establish identity."
          icon={Mic}
          actions={
            <>
              <Button size="sm" variant="secondary" icon={RefreshCw} onClick={onRefresh}>
                Refresh links
              </Button>
              {result.report_id && (
                <Button size="sm" icon={ArrowRight} onClick={() => navigate(`/reports/${result.report_id}`)}>
                  Open report
                </Button>
              )}
            </>
          }
        />
        <ModelStatusNote result={result} />
        <div className="grid gap-6 p-5 lg:grid-cols-[1.2fr_1fr]">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <Badge value={result.classification} className="px-3 py-1 text-[11px]" />
              <span className="font-mono text-[11px] text-slate-500">{result.job_id}</span>
              <span className="font-mono text-[11px] text-slate-500">· {result.aggregation ?? 'Window aggregation not recorded'}</span>
            </div>
            <div className="mt-5 flex items-end gap-4">
              <div>
                <p className="kicker">Decision score</p>
                <p className="mt-1 font-mono text-4xl font-semibold tracking-tight text-white">{formatScore(result.score)}</p>
              </div>
              <div className="pb-1.5 text-xs text-slate-500">
                <p>
                  Thresholds: low <span className="font-mono text-amber-300">{formatScore(result.threshold_low)}</span> · high{' '}
                  <span className="font-mono text-rose-300">{formatScore(result.threshold_high)}</span>
                </p>
                <p className="mt-0.5">{result.score_is_calibrated_probability ? 'Calibrated probability.' : 'Calibrated decision score, not a probability.'}</p>
              </div>
            </div>
            <div className="mt-4">
              <ScoreBar
                score={result.score}
                thresholdLow={result.threshold_low}
                thresholdHigh={result.threshold_high}
                classification={result.classification}
              />
            </div>
            <p className="mt-4 text-sm leading-relaxed text-slate-300">
              <span className="font-medium text-slate-100">Why this result: </span>
              {result.reason ?? 'No explanation was recorded.'}
            </p>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">{result.score_interpretation}</p>
            {result.suspicious_timestamps.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="kicker">Suspicious windows</span>
                {result.suspicious_timestamps.map((start, index) => (
                  <span key={`${start}-${index}`} className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 font-mono text-[11px] text-rose-200">
                    {Number(start).toFixed(2)} s
                  </span>
                ))}
              </div>
            )}
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
            <KeyValue label="Architecture" value={result.architecture ?? '—'} mono />
            <KeyValue label="Model version" value={result.model_version ?? '—'} mono />
            <KeyValue label="Model status" value={<Badge value={result.model_status ?? 'UNKNOWN'} />} />
            <KeyValue label="Processing time" value={formatMs(result.processing_ms)} />
            <KeyValue label="Duration" value={formatSeconds(result.duration_seconds)} />
            <KeyValue label="Original audio" value={`${result.original_sample_rate ?? '—'} Hz · ${result.original_channels ?? '—'} ch`} />
            <KeyValue label="Analysis rate" value={`${result.sample_rate ?? 16000} Hz`} />
            <KeyValue label="Windows" value={`${formatSeconds(result.window_seconds)} / hop ${formatSeconds(result.hop_seconds)}`} />
            <div className="col-span-2">
              <KeyValue label="Dataset" value={result.dataset ?? '—'} />
            </div>
            <div className="col-span-2">
              <KeyValue label="Decoder" value={result.decoder ?? '—'} mono />
            </div>
          </dl>
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardHeader kicker="Playback" title="Source recording" icon={Volume2} description="Private media, served through a short-lived signed link." />
          <div className="space-y-3 p-5">
            {media?.content_url ? (
              <audio controls preload="metadata" src={media.content_url} className="w-full" aria-label="Audio playback">
                Your browser does not support audio playback.
              </audio>
            ) : (
              <Alert tone="info">The media link is unavailable. Use Refresh links to request a new signed link.</Alert>
            )}
            <dl className="grid grid-cols-2 gap-3 pt-1">
              <KeyValue label="File" value={media?.original_filename ?? '—'} />
              <KeyValue label="SHA-256" value={<span className="break-all font-mono text-[10px]">{media?.sha256 ?? '—'}</span>} />
              <KeyValue label="Uploaded" value={formatDateTime(media?.created_at)} />
              <KeyValue label="Retention ends" value={formatDateTime(media?.expires_at)} />
            </dl>
            <p className="text-[11px] leading-relaxed text-slate-500">
              Signed media links expire after {media?.content_url_expires_in_seconds ?? 300} seconds. Use Refresh links to renew them.
            </p>
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Signal view" title="Waveform envelope" icon={Play} description="Normalized amplitude peaks from the decoded 16 kHz mono signal." />
          <div className="p-4">
            <WaveformChart waveform={result.waveform} />
          </div>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.25fr_0.75fr]">
        <Card>
          <CardHeader
            kicker="Spectral evidence"
            title="Log-Mel spectrogram"
            icon={FileSearch}
            description="Visualization of frequency energy over time. Rose outlines mark windows classified as suspicious. A visualization is not proof of manipulation."
          />
          <div className="p-5">
            <Spectrogram
              values={result.spectrogram?.values}
              durationSeconds={result.spectrogram?.duration_seconds ?? result.duration_seconds}
              suspiciousWindows={suspiciousSegments.map((s) => ({ start: s.start_seconds, end: s.end_seconds }))}
            />
            {spectrogramEvidence?.artifact_url && (
              <div className="mt-5 rounded-xl border border-slate-800 bg-ink-950/50 p-3">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <p className="kicker">Saved artifact · private image</p>
                  <Link to={`/evidence?job=${result.analysis_id}`} className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">
                    Open evidence explorer <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                  </Link>
                </div>
                <img
                  src={spectrogramEvidence.artifact_url}
                  alt="Saved Log-Mel spectrogram artifact with suspicious windows outlined"
                  className="max-h-72 w-full rounded-lg border border-slate-800 object-contain"
                />
                <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{spectrogramEvidence.description}</p>
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Spectral summary" title="MFCC and indicators" icon={Info} description="Compact spectral statistics for analyst review. They are not a fraud probability." />
          <div className="space-y-4 p-5">
            {mfccMean.length > 0 ? (
              <>
                <div className="table-shell">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 font-mono text-[10px] uppercase tracking-wider text-slate-500">
                        <th className="px-3 py-2">Coefficient</th>
                        <th className="px-3 py-2">Mean</th>
                        <th className="px-3 py-2">Std</th>
                      </tr>
                    </thead>
                    <tbody>
                      {mfccMean.map((value: number, index: number) => (
                        <tr key={index} className="border-b border-slate-800/50 last:border-0">
                          <td className="px-3 py-1.5 font-mono text-slate-400">MFCC {index + 1}</td>
                          <td className="px-3 py-1.5 font-mono text-slate-200">{Number(value).toFixed(2)}</td>
                          <td className="px-3 py-1.5 font-mono text-slate-400">{Number(mfccStd[index] ?? 0).toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="text-[11px] leading-relaxed text-slate-500">{String(result.features?.mfcc?.note ?? '')}</p>
              </>
            ) : (
              <p className="text-xs text-slate-500">MFCC summary is not available for this result.</p>
            )}
            <div>
              <p className="kicker mb-2">Flags</p>
              {result.flags.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2 text-xs text-slate-400">
                  No rule-based flags were raised. This does not prove the audio is genuine.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {result.flags.map((flag) => (
                    <li key={flag} className="flex items-start gap-2 rounded-lg border border-amber-500/25 bg-amber-500/[0.06] px-3 py-2 text-xs text-amber-100">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" aria-hidden />
                      <span>{flag}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          kicker="Windowed decisions"
          title="Segment timeline"
          icon={ListChecks}
          description={`Scores for each ${formatSeconds(result.window_seconds)} window with a ${formatSeconds(result.hop_seconds)} hop. The recording-level score is ${result.aggregation ?? 'aggregated across windows'}.`}
        />
        <div className="p-5">
          {result.segments.length === 0 ? (
            <EmptyState icon={ListChecks} title="No segments were recorded" description="The model returned a recording-level result without a window timeline." />
          ) : (
            <div className="table-shell max-h-[360px] overflow-y-auto">
              <table className="data-table min-w-[560px]">
                <thead className="sticky top-0 z-10">
                  <tr>
                    <th>#</th>
                    <th>Window</th>
                    <th>Score</th>
                    <th>Classification</th>
                    <th className="w-[34%]">Position</th>
                  </tr>
                </thead>
                <tbody>
                  {result.segments.map((segment, index) => (
                    <tr key={segment.index ?? index}>
                      <td className="font-mono text-xs text-slate-500">{String(segment.index ?? index).padStart(2, '0')}</td>
                      <td className="whitespace-nowrap font-mono text-xs">
                        {formatClock(segment.start_seconds)} – {formatClock(segment.end_seconds)}
                      </td>
                      <td className="font-mono text-xs text-slate-100">{formatScore(segment.score)}</td>
                      <td>
                        <Badge value={segment.classification} />
                      </td>
                      <td>
                        <ScoreBar score={segment.score} classification={segment.classification} compact />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader kicker="Interpretation boundaries" title="Limitations" icon={ShieldAlert} />
          <ul className="space-y-2 p-5 text-xs leading-relaxed text-slate-400">
            {result.limitations.map((item, index) => (
              <li key={index} className="flex items-start gap-2">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-500" aria-hidden />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader kicker="Evidence register" title="Stored evidence items" icon={FileSearch} />
          <div className="p-5">
            {result.evidence.length === 0 ? (
              <p className="text-xs text-slate-500">No evidence items were attached to this job.</p>
            ) : (
              <ul className="space-y-2.5">
                {result.evidence.map((item) => (
                  <li key={item.id} className="panel-soft p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge value={item.type} tone="NEUTRAL" dot={false} />
                      <Badge value={item.label ?? 'EVIDENCE'} tone="NEUTRAL" dot={false} />
                      <span className="font-mono text-[10px] text-slate-500">#{item.id}</span>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{item.description ?? 'No description.'}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function AudioWorkspace() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const jobParamRaw = searchParams.get('job');
  const jobParam = jobParamRaw && /^\d+$/.test(jobParamRaw) ? Number(jobParamRaw) : null;
  const [file, setFile] = useState<File | null>(null);
  const [uploadedMedia, setUploadedMedia] = useState<MediaFile | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const { job, loading, error: pollError, load, reset } = useJobPolling(jobParam);
  const canAnalyze = user?.role !== 'VIEWER';

  useEffect(() => {
    if (jobParam === null) {
      setUploadedMedia(null);
    }
  }, [jobParam]);

  const startAnalysis = async () => {
    if (!file) return;
    setActionError(null);
    setBusy(true);
    try {
      const form = new FormData();
      form.append('media_type', 'AUDIO');
      form.append('file', file);
      const media = await api.upload<MediaFile>('/media/upload', form);
      setUploadedMedia(media);
      const queued = await api.post<{ analysis_id: number; job_id: string }>('/audio/analyze', { media_id: media.id });
      if (jobParam === queued.analysis_id) {
        await load(queued.analysis_id);
      } else {
        setSearchParams({ job: String(queued.analysis_id) });
      }
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const result = job?.status === 'COMPLETED' ? job.audio_result : null;
  const activeMedia = job?.media ?? result?.media ?? uploadedMedia;
  const showActive = Boolean(job && (job.status === 'QUEUED' || job.status === 'RUNNING'));

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Independent pipeline · Audio only"
        title="Audio deepfake analyzer"
        description="Submit a voice recording for windowed manipulation scoring. The result is an audio-only finding with its own threshold, evidence and limitations."
      />

      {!canAnalyze && (
        <Alert tone="info" title="Read-only role">
          Your account has the Viewer role. You can inspect analyses from links, but uploads and new jobs are disabled.
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <Card>
          <CardHeader kicker="Step 1 · Evidence intake" title="Upload audio" icon={Mic} description="WAV, FLAC, MP3 or M4A. Files are stored privately and expire after the retention period." />
          <div className="space-y-4 p-5">
            <FileDropzone
              accept=".wav,.flac,.mp3,.m4a"
              hint="Maximum 50 MB. Maximum duration is enforced by the server. Uploading does not analyze the file until you start the job."
              file={file}
              onFile={setFile}
              disabled={!canAnalyze || busy}
              label="Select audio file"
            />
            {actionError && (
              <Alert tone="danger" title="Could not start the analysis">
                {actionError}
              </Alert>
            )}
            <div className="flex flex-wrap items-center gap-3">
              <Button icon={Play} onClick={() => void startAnalysis()} loading={busy} disabled={!canAnalyze || !file}>
                {busy ? 'Uploading and queuing…' : 'Upload & analyze'}
              </Button>
              {(file || job) && (
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busy}
                  onClick={() => {
                    setFile(null);
                    setActionError(null);
                    reset();
                    setSearchParams({});
                  }}
                >
                  Clear workspace
                </Button>
              )}
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              Media is accepted only if its extension and binary signature match an audio format. You can delete uploaded media and derived results from Settings.
            </p>
            {activeMedia && !result && (
              <div className="rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2 text-xs text-slate-400">
                Active file: <span className="text-slate-200">{activeMedia.original_filename}</span> · {formatSeconds(activeMedia.duration_seconds)} ·{' '}
                {activeMedia.original_filename ? `${activeMedia.size_bytes} bytes` : ''}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Step 2 · Processing" title="What happens to your file" icon={ListChecks} description="Every stage is deterministic. The finding is stored with model version, thresholds and evidence." />
          <div className="p-5">
            <ol className="space-y-3">
              {STEPS.map((step, index) => (
                <li key={step} className="flex items-start gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-slate-700 bg-slate-800/60 font-mono text-[10px] text-cyan-200">
                    {String(index + 1).padStart(2, '0')}
                  </span>
                  <span className="pt-0.5 text-xs leading-relaxed text-slate-300">{step}</span>
                </li>
              ))}
            </ol>
            <div className="mt-4 rounded-xl border border-slate-800 bg-ink-950/40 p-3.5">
              <p className="text-xs leading-relaxed text-slate-400">
                <span className="font-medium text-slate-200">No merged score.</span> If the same conversation includes video, submit the video separately. Sentinel never
                combines audio and video scores into one fake probability.
              </p>
            </div>
          </div>
        </Card>
      </div>

      {loading && !job && <LoadingPanel label="Loading analysis job…" />}

      {!loading && (pollError || (job && job.status === 'FAILED')) && (
        <Alert tone="danger" title={job?.status === 'FAILED' ? 'Analysis failed' : 'Could not load the job'}>
          <p>{pollError ?? job?.error_message ?? 'The job did not complete.'}</p>
          {jobParam != null && (
            <button type="button" className="mt-2 text-xs font-medium text-rose-100 underline underline-offset-2" onClick={() => void load(jobParam)}>
              Try again
            </button>
          )}
        </Alert>
      )}

      {showActive && job && <ActiveJobPanel job={job} />}

      {job && job.status === 'COMPLETED' && result && <AudioResultView job={job} result={result} onRefresh={() => (jobParam != null ? void load(jobParam) : undefined)} />}

      {job && job.status === 'COMPLETED' && !result && (
        <Alert tone="warning" title="Result record missing">
          The job completed, but no audio result payload was returned. Reload the job or contact an administrator.
        </Alert>
      )}

      {!job && !loading && !busy && (
        <EmptyState
          icon={Mic}
          title="No audio result in the workspace yet"
          description="Upload a recording above and start an analysis. The independent finding, window timeline, spectrogram and evidence will appear here. You can reopen past jobs from Investigation history."
          action={
            <Link to="/history" className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">
              Open investigation history <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Link>
          }
        />
      )}
    </div>
  );
}
