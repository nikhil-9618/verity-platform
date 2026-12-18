import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  FileSearch,
  Film,
  ListChecks,
  Play,
  RefreshCw,
  ScanFace,
  ShieldAlert,
  Video,
} from 'lucide-react';
import { FileDropzone } from '../../components/FileDropzone';
import { FrameTimelineChart } from '../../components/charts';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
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
import { formatDateTime, formatMs, formatScore, formatSeconds } from '../../utils/format';

const STEPS = [
  'Validate container extension, binary signature and probe streams.',
  'Sample frames evenly (up to 2 per second, capped by configuration).',
  'Detect faces with YuNet (Haar cascade fallback) and crop each face.',
  'Score every face crop with the independent video model.',
  'Aggregate with the median; flag large score or face-box jumps.',
  'Persist frame evidence, timeline image, signed links and a report.',
];

function ActiveJobPanel({ job }: { job: AnalysisJobDetail }) {
  return (
    <Card className="p-6">
      <div className="flex flex-col items-center gap-3 py-8 text-center">
        <Spinner className="h-7 w-7" />
        <h3 className="text-base font-semibold text-white">{job.status === 'QUEUED' ? 'Analysis queued' : 'Running video analysis'}</h3>
        <p className="max-w-md text-xs leading-relaxed text-slate-400">
          {job.status === 'QUEUED'
            ? 'The job is waiting for a worker. Keep this page open; the status refreshes automatically.'
            : 'Sampling frames, detecting faces and scoring face crops. Short clips usually finish in a few seconds on CPU.'}
        </p>
        <div className="mt-2 flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.16em] text-slate-500">
          <Badge value={job.status} />
          <span>{job.job_id}</span>
        </div>
      </div>
    </Card>
  );
}

function VideoResultView({
  job,
  result,
  onRefresh,
}: {
  job: AnalysisJobDetail;
  result: NonNullable<AnalysisJobDetail['video_result']>;
  onRefresh: () => void;
}) {
  const navigate = useNavigate();
  const media = job.media ?? result.media;
  const frameEvidence = result.evidence.filter((e) => e.type === 'VIDEO_FRAME' && e.artifact_url);
  const timelineImage = result.evidence.find((e) => e.type === 'VIDEO_TIMELINE' && e.artifact_url);
  const temporalEvents = Array.isArray(result.temporal_consistency?.events) ? result.temporal_consistency.events : [];
  const heuristicThresholds = result.temporal_consistency?.heuristic_thresholds ?? {};
  const outputFlags = Array.isArray(result.temporal_consistency?.flags) ? result.temporal_consistency.flags : [];
  const video = result.video ?? {};

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          kicker="Independent video finding"
          title="Video authenticity result"
          description="This classification comes only from the video pipeline. It is not merged with any audio finding and does not establish identity."
          icon={Video}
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
        <Alert tone="warning" title={`Model status: ${result.model_status ?? 'UNKNOWN'} — not production validated`} className="mx-5 mt-5 mb-0">
          <p>
            This model was trained on a single-identity synthetic development corpus. It is not validated on FaceForensics++, Celeb-DF, DFDC or WildDeepfake.
            A GENUINE finding only means no manipulation signal was found by this model.
          </p>
          <p className="mt-1">Dataset: {result.dataset ?? 'not recorded'}.</p>
        </Alert>
        <div className="grid gap-6 p-5 lg:grid-cols-[1.2fr_1fr]">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <Badge value={result.classification} className="px-3 py-1 text-[11px]" />
              <span className="font-mono text-[11px] text-slate-500">{result.job_id}</span>
              <span className="font-mono text-[11px] text-slate-500">· video-level finding</span>
            </div>
            <div className="mt-5 flex flex-wrap items-end gap-x-6 gap-y-2">
              <div>
                <p className="kicker">Video-level decision score</p>
                <p className="mt-1 font-mono text-4xl font-semibold tracking-tight text-white">{formatScore(result.score)}</p>
              </div>
              <div className="pb-1.5 text-xs text-slate-500">
                <p>
                  Thresholds: low <span className="font-mono text-amber-300">{formatScore(result.threshold_low)}</span> · high{' '}
                  <span className="font-mono text-rose-300">{formatScore(result.threshold_high)}</span>
                  {result.threshold_low === result.threshold_high && <span className="ml-2 text-slate-500">(single operating threshold)</span>}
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
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <span className="kicker">Suspicious frames</span>
              {result.suspicious_timestamps.length === 0 ? (
                <span className="text-xs text-slate-400">No frame crossed the high threshold.</span>
              ) : (
                result.suspicious_timestamps.map((item: any, index: number) => (
                  <span key={index} className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 font-mono text-[11px] text-rose-200">
                    {Number(item.timestamp_seconds ?? 0).toFixed(1)} s · {formatScore(item.score)}
                  </span>
                ))
              )}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
            <KeyValue label="Architecture" value={result.architecture ?? '—'} mono />
            <KeyValue label="Model version" value={result.model_version ?? '—'} mono />
            <KeyValue label="Model status" value={<Badge value={result.model_status ?? 'UNKNOWN'} />} />
            <KeyValue label="Processing time" value={formatMs(result.processing_ms)} />
            <KeyValue label="Video" value={`${video.width ?? '—'}×${video.height ?? '—'} · ${video.fps ?? '—'} fps`} />
            <KeyValue label="Duration" value={formatSeconds(video.duration_seconds ?? media?.duration_seconds)} />
            <KeyValue label="Sampled frames" value={`${video.sampled_frames ?? result.timeline.length} of ${video.frame_count ?? '—'} frames`} />
            <KeyValue label="Face frames scored" value={`${video.face_frames ?? result.timeline.filter((f) => f.face_detected).length}`} />
            <KeyValue label="Sampling interval" value={formatSeconds(video.sampling_interval_seconds, 1)} />
            <KeyValue label="Face detector" value={video.face_detector ?? '—'} mono />
            <div className="col-span-2">
              <KeyValue label="Aggregation" value={result.aggregation ?? '—'} />
            </div>
            <div className="col-span-2">
              <KeyValue label="Dataset" value={result.dataset ?? '—'} />
            </div>
          </dl>
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader kicker="Playback" title="Video preview" icon={Film} description="Private media served through a short-lived signed link. Playback is for analyst review only." />
          <div className="space-y-3 p-5">
            {media?.content_url ? (
              <video controls preload="metadata" src={media.content_url} className="max-h-[360px] w-full rounded-xl border border-slate-800 bg-black" aria-label="Video playback">
                Your browser does not support video playback.
              </video>
            ) : (
              <Alert tone="info">The media link is unavailable. Use Refresh links to request a new signed link.</Alert>
            )}
            <dl className="grid grid-cols-2 gap-3">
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
          <CardHeader
            kicker="Face-frame timeline"
            title="Decision score over time"
            icon={ListChecks}
            description="Bars show calibrated face-frame scores. Dashed lines are the decision thresholds from validation data."
          />
          <div className="p-4">
            <FrameTimelineChart timeline={result.timeline} thresholdLow={result.threshold_low} thresholdHigh={result.threshold_high} />
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-500">
              <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-[#2DD4BF]" /> Genuine</span>
              <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-[#FBBF24]" /> Inconclusive</span>
              <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-[#FB7185]" /> Suspicious</span>
              <span className="ml-auto normal-case">Median of face-frame scores</span>
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          kicker="Visual evidence"
          title="Frame artifacts and suspicious faces"
          icon={ScanFace}
          description="Face crops and montage frames saved as private evidence. Boxes and labels are for review; a suspicious frame does not prove the full video is manipulated."
          actions={
            <Link to={`/evidence?job=${result.analysis_id}`} className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">
              Open evidence explorer <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Link>
          }
        />
        <div className="space-y-5 p-5">
          {timelineImage?.artifact_url && (
            <div>
              <p className="kicker mb-2">Saved timeline montage</p>
              <img
                src={timelineImage.artifact_url}
                alt="Saved timeline montage of sampled video frames with face boxes and scores"
                className="w-full rounded-xl border border-slate-800 bg-ink-950 object-contain"
              />
              <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{timelineImage.description}</p>
            </div>
          )}
          <div>
            <p className="kicker mb-2">High-scoring face crops ({frameEvidence.length})</p>
            {frameEvidence.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 px-4 py-6 text-center text-xs text-slate-500">
                No high-scoring face frames were saved for this video. Suspicious frames, when present, are stored as private crop artifacts.
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {frameEvidence.map((item) => (
                  <figure key={item.id} className="panel-soft overflow-hidden">
                    <img
                      src={item.artifact_url ?? ''}
                      alt={`Saved face crop at ${formatSeconds(item.start_seconds)}`}
                      className="aspect-video w-full bg-ink-950 object-contain"
                    />
                    <figcaption className="space-y-1.5 p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs text-cyan-200">t = {formatSeconds(item.start_seconds)}</span>
                        <span className="font-mono text-xs text-rose-300">score {formatScore(item.score)}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge value={item.type} tone="NEUTRAL" dot={false} />
                        {item.frame_index != null && (
                          <span className="font-mono text-[10px] text-slate-500">frame {item.frame_index}</span>
                        )}
                      </div>
                      <p className="text-[11px] leading-relaxed text-slate-400">{item.description}</p>
                    </figcaption>
                  </figure>
                ))}
              </div>
            )}
          </div>
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-[0.9fr_1.1fr]">
        <Card>
          <CardHeader
            kicker="Temporal review"
            title="Temporal consistency heuristics"
            icon={Clock}
            description="Rule-based checks for abrupt frame-score changes and face-box jitter. Not a model output and not proof of temporal editing."
          />
          <div className="space-y-4 p-5">
            <dl className="grid grid-cols-2 gap-3">
              <KeyValue label="Consistency index" value={result.temporal_consistency?.consistency_index != null ? Number(result.temporal_consistency.consistency_index).toFixed(3) : '—'} mono />
              <KeyValue label="Mean |score delta|" value={result.temporal_consistency?.mean_abs_score_delta != null ? Number(result.temporal_consistency.mean_abs_score_delta).toFixed(4) : '—'} mono />
              <KeyValue label="Compared pairs" value={String(result.temporal_consistency?.compared_pairs ?? '—')} />
              <KeyValue label="Face-box shift events" value={String(result.temporal_consistency?.box_shift_events ?? '—')} />
              <KeyValue label="Score-jump rule" value={`Δ ≥ ${heuristicThresholds.score_jump ?? '—'}`} mono />
              <KeyValue label="Face-box IoU rule" value={`IoU < ${heuristicThresholds.face_box_iou ?? '—'}`} mono />
            </dl>
            <p className="text-[11px] leading-relaxed text-slate-500">
              Method: {result.temporal_consistency?.method ?? 'not recorded'}. Model-based: {String(result.temporal_consistency?.model_based ?? false)}.
            </p>
            <div>
              <p className="kicker mb-2">Temporal review events</p>
              {temporalEvents.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2 text-xs text-slate-400">
                  No abrupt score changes or face-box jumps were detected between sampled faces.
                </p>
              ) : (
                <ul className="scroll-thin max-h-64 space-y-2 overflow-y-auto pr-1">
                  {temporalEvents.map((event: any, index: number) => (
                    <li key={index} className="rounded-lg border border-amber-500/25 bg-amber-500/[0.06] p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[11px] text-amber-200">
                          {formatSeconds(event.start_seconds)} → {formatSeconds(event.end_seconds)}
                        </span>
                        <Badge value={event.label ?? 'REVIEW'} />
                      </div>
                      <p className="mt-1.5 text-xs leading-relaxed text-amber-50/85">{event.description}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Windowed decisions" title="Sampled frame table" icon={ListChecks} description="Every sampled frame, including frames with no detected face. Only face frames contribute to the video-level score." />
          <div className="p-5">
            {result.timeline.length === 0 ? (
              <EmptyState icon={ListChecks} title="No frames were sampled" description="The video could not be decoded into sampled frames." />
            ) : (
              <div className="table-shell max-h-[380px] overflow-y-auto">
                <table className="data-table min-w-[600px]">
                  <thead className="sticky top-0 z-10">
                    <tr>
                      <th>Frame</th>
                      <th>Time</th>
                      <th>Face</th>
                      <th>Score</th>
                      <th>Classification</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.timeline.map((entry, index) => (
                      <tr key={`${entry.timestamp_seconds}-${entry.frame_index ?? index}`}>
                        <td className="font-mono text-xs text-slate-500">{entry.frame_index ?? index}</td>
                        <td className="font-mono text-xs">{formatSeconds(entry.timestamp_seconds)}</td>
                        <td className="text-xs">
                          {entry.face_detected ? (
                            <span className="text-slate-200">
                              Yes <span className="font-mono text-[10px] text-slate-500">({Math.round(Number(entry.face_confidence ?? 0) * 100)}%)</span>
                            </span>
                          ) : (
                            <span className="text-slate-500">No face</span>
                          )}
                        </td>
                        <td className="font-mono text-xs text-slate-100">{formatScore(entry.score)}</td>
                        <td>
                          <Badge value={String(entry.classification ?? 'NOT_AVAILABLE')} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader kicker="Interpretation boundaries" title="Flags and limitations" icon={ShieldAlert} />
          <div className="space-y-4 p-5">
            <div>
              <p className="kicker mb-2">Flags</p>
              {result.flags.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2 text-xs text-slate-400">
                  No rule-based flags were raised. This does not prove the video is genuine.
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
            <ul className="space-y-2 text-xs leading-relaxed text-slate-400">
              {result.limitations.map((item, index) => (
                <li key={index} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-500" aria-hidden />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
        <Card>
          <CardHeader kicker="Evidence register" title="Stored evidence items" icon={FileSearch} />
          <div className="p-5">
            {result.evidence.length === 0 ? (
              <p className="text-xs text-slate-500">No evidence items were attached to this job.</p>
            ) : (
              <ul className="scroll-thin max-h-[320px] space-y-2.5 overflow-y-auto pr-1">
                {result.evidence.map((item) => (
                  <li key={item.id} className="panel-soft p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge value={item.type} tone="NEUTRAL" dot={false} />
                      <Badge value={item.label ?? 'EVIDENCE'} tone="NEUTRAL" dot={false} />
                      {item.start_seconds != null && (
                        <span className="font-mono text-[10px] text-slate-500">t = {formatSeconds(item.start_seconds)}</span>
                      )}
                      <span className="ml-auto font-mono text-[10px] text-slate-500">#{item.id}</span>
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

export function VideoWorkspace() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const jobParamRaw = searchParams.get('job');
  const jobParam = jobParamRaw && /^\d+$/.test(jobParamRaw) ? Number(jobParamRaw) : null;
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const { job, loading, error: pollError, load, reset } = useJobPolling(jobParam);
  const canAnalyze = user?.role !== 'VIEWER';

  const startAnalysis = async () => {
    if (!file) return;
    setActionError(null);
    setBusy(true);
    try {
      const form = new FormData();
      form.append('media_type', 'VIDEO');
      form.append('file', file);
      const media = await api.upload<MediaFile>('/media/upload', form);
      const queued = await api.post<{ analysis_id: number; job_id: string }>('/video/analyze', { media_id: media.id });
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

  const result = job?.status === 'COMPLETED' ? job.video_result : null;
  const showActive = Boolean(job && (job.status === 'QUEUED' || job.status === 'RUNNING'));

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Independent pipeline · Video only"
        title="Video deepfake analyzer"
        description="Submit a video clip for face-focused frame scoring and temporal review. The result is a video-only finding with its own threshold, evidence and limitations."
      />

      {!canAnalyze && (
        <Alert tone="info" title="Read-only role">
          Your account has the Viewer role. You can inspect analyses from links, but uploads and new jobs are disabled.
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <Card>
          <CardHeader kicker="Step 1 · Evidence intake" title="Upload video" icon={Video} description="MP4, MOV or AVI. Files are stored privately and expire after the retention period." />
          <div className="space-y-4 p-5">
            <FileDropzone
              accept=".mp4,.mov,.avi"
              hint="Maximum 50 MB. Sampling is capped by server configuration (first 30 seconds are analyzed for the default model; see model metadata)."
              file={file}
              onFile={setFile}
              disabled={!canAnalyze || busy}
              label="Select video file"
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
              Video is accepted only if its extension and container signature match a supported format. A video with too few detectable faces returns INCONCLUSIVE instead of a guess.
            </p>
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Step 2 · Processing" title="How the video is examined" icon={ListChecks} description="The pipeline focuses on faces because most face-swap and reenactment manipulations are local to the face region." />
          <div className="p-5">
            <ol className="space-y-3">
              {STEPS.map((step, index) => (
                <li key={step} className="flex items-start gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-slate-700 bg-slate-800/60 font-mono text-[10px] text-violet-200">
                    {String(index + 1).padStart(2, '0')}
                  </span>
                  <span className="pt-0.5 text-xs leading-relaxed text-slate-300">{step}</span>
                </li>
              ))}
            </ol>
            <div className="mt-4 rounded-xl border border-slate-800 bg-ink-950/40 p-3.5">
              <p className="text-xs leading-relaxed text-slate-400">
                <span className="font-medium text-slate-200">No merged score.</span> A video with genuine-looking frames does not prove the speaker is who they claim to be.
                Verify identity separately with a trusted channel.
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

      {job && job.status === 'COMPLETED' && result && <VideoResultView job={job} result={result} onRefresh={() => (jobParam != null ? void load(jobParam) : undefined)} />}

      {job && job.status === 'COMPLETED' && !result && (
        <Alert tone="warning" title="Result record missing">
          The job completed, but no video result payload was returned. Reload the job or contact an administrator.
        </Alert>
      )}

      {!job && !loading && !busy && (
        <EmptyState
          icon={Video}
          title="No video result in the workspace yet"
          description="Upload a clip above and start an analysis. The independent finding, face-frame timeline, evidence images and temporal review will appear here. You can reopen past jobs from Investigation history."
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
