import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  Download,
  FileText,
  History,
  ListChecks,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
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
} from '../components/ui';
import { api, downloadReportPdf, errorMessage } from '../services/api';
import type { ReportSnapshot, ReportSummary } from '../types';
import { formatDateTime, formatScore, formatSeconds, prettyLabel } from '../utils/format';

const ACTION_TITLES: Record<string, string> = {
  DO_NOT_TRANSFER_FUNDS: 'Do not transfer funds',
  DO_NOT_SHARE_SENSITIVE_INFORMATION: 'Do not share sensitive information',
  VERIFY_USING_TRUSTED_CHANNEL: 'Verify using a trusted channel',
  DO_NOT_ACT_ON_REQUEST_YET: 'Do not act yet',
  DO_NOT_ACT_ON_REQUEST: 'Do not act on this request',
  DO_NOT_ACCEPT_MEDIA_AS_PROOF: 'Do not treat the media as proof',
  ESCALATE_SECURITY_REVIEW: 'Escalate for security review',
  TREAT_MEDIA_AS_INCONCLUSIVE: 'Treat linked media as inconclusive',
  FOLLOW_ORGANIZATION_APPROVAL_PROCESS: 'Follow the normal approval process',
  PROCEED_WITH_NORMAL_CAUTION: 'Proceed with normal caution',
};

function numericJobId(jobId?: string | null): string | null {
  if (!jobId) return null;
  const match = jobId.match(/(\d+)$/);
  return match ? String(Number(match[1])) : null;
}

function FindingsSection({
  title,
  kind,
  findings,
  onOpen,
}: {
  title: string;
  kind: 'audio' | 'video';
  findings: Record<string, any> | null;
  onOpen?: (jobId: string) => void;
}) {
  if (!findings) {
    return (
      <Card>
        <CardHeader kicker="Independent pipeline" title={title} description={`No ${kind} findings are attached to this report.`} />
        <div className="p-5 text-xs text-slate-500">The {kind} pipeline did not contribute to this report.</div>
      </Card>
    );
  }
  const model = findings.model_information ?? {};
  const jobNum = numericJobId(findings.job_id);
  return (
    <Card>
      <CardHeader
        kicker={`Independent ${kind} pipeline`}
        title={title}
        description="Presented separately from the other pipeline and from identity verification. Never merged into one score."
        actions={<Badge value={String(findings.classification ?? 'INCONCLUSIVE')} />}
      />
      <div className="space-y-4 p-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="kicker">Decision score</p>
            <p className="mt-1 font-mono text-3xl font-semibold text-white">{formatScore(findings.score)}</p>
          </div>
          <div className="text-right font-mono text-[11px] text-slate-500">
            <p>job {findings.job_id}</p>
            <p>
              low {formatScore(findings.threshold_low)} · high {formatScore(findings.threshold_high)}
            </p>
          </div>
        </div>
        <ScoreBar
          score={findings.score}
          thresholdLow={findings.threshold_low}
          thresholdHigh={findings.threshold_high}
          classification={String(findings.classification ?? '')}
        />
        <p className="text-xs leading-relaxed text-slate-300">{findings.reason ?? 'No explanation recorded.'}</p>
        <p className="text-[11px] leading-relaxed text-slate-500">{findings.score_interpretation}</p>
        <dl className="grid grid-cols-2 gap-3 rounded-xl border border-slate-800 bg-ink-950/40 p-3.5">
          <KeyValue label="Architecture" value={model.architecture ?? '—'} mono />
          <KeyValue label="Model version" value={model.model_version ?? '—'} mono />
          <KeyValue label="Model status" value={<Badge value={model.model_status ?? 'UNKNOWN'} />} />
          <KeyValue label="Aggregation" value={prettyLabel(findings.aggregation)} />
          <div className="col-span-2">
            <KeyValue label="Dataset" value={model.dataset ?? '—'} />
          </div>
          {kind === 'video' && (
            <>
              <KeyValue label="Sampled frames" value={String(findings.video?.sampled_frames ?? '—')} />
              <KeyValue label="Face frames" value={String(findings.video?.face_frames ?? '—')} />
            </>
          )}
          {kind === 'audio' && (
            <>
              <KeyValue label="Duration" value={formatSeconds(findings.duration_seconds)} />
              <KeyValue label="Window / hop" value={`${formatSeconds(findings.window_seconds)} / ${formatSeconds(findings.hop_seconds)}`} />
            </>
          )}
        </dl>
        {Array.isArray(findings.flags) && findings.flags.length > 0 && (
          <div>
            <p className="kicker mb-1.5">Flags</p>
            <ul className="space-y-1.5">
              {findings.flags.map((flag: string) => (
                <li key={flag} className="flex items-start gap-2 rounded-lg border border-amber-500/25 bg-amber-500/[0.05] px-3 py-2 text-xs text-amber-100">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" aria-hidden />
                  {flag}
                </li>
              ))}
            </ul>
          </div>
        )}
        {onOpen && jobNum && (
          <button type="button" onClick={() => onOpen(jobNum)} className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200">
            Open full {kind} analysis <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        )}
      </div>
    </Card>
  );
}

function ReportDetail({ reportId }: { reportId: string }) {
  const navigate = useNavigate();
  const [report, setReport] = useState<ReportSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get<ReportSnapshot>(`/reports/${encodeURIComponent(reportId)}`);
      setReport(data);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => {
    void load();
  }, [load]);

  const exportPdf = async () => {
    setPdfError(null);
    setPdfBusy(true);
    try {
      await downloadReportPdf(reportId);
    } catch (err) {
      setPdfError(errorMessage(err));
    } finally {
      setPdfBusy(false);
    }
  };

  if (loading && !report) return <LoadingPanel label={`Loading report ${reportId}…`} />;
  if (error || !report) {
    return (
      <div className="space-y-4">
        <Link to="/reports" className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> All reports
        </Link>
        <Alert tone="danger" title="Could not load the report">
          {error ?? 'Report not found.'}
        </Alert>
      </div>
    );
  }

  const verification = report.verification;
  const analysis = report.analysis;
  const linkedJobId = analysis?.job_id ?? verification?.linked_audio_job_id ?? verification?.linked_video_job_id;

  return (
    <div className="space-y-6">
      <div>
        <Link to="/reports" className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> All reports
        </Link>
      </div>

      <PageHeader
        kicker={`Forensic report · ${report.report_id}`}
        title={report.title}
        description={`Generated ${formatDateTime(report.generated_at)} · created ${formatDateTime(report.created_at)} · ${prettyLabel(report.kind)} report`}
        actions={
          <>
            <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
              Reload
            </Button>
            <Button size="sm" icon={Download} onClick={() => void exportPdf()} loading={pdfBusy}>
              {pdfBusy ? 'Preparing PDF…' : 'Download PDF'}
            </Button>
          </>
        }
      />

      {pdfError && (
        <Alert tone="danger" title="PDF export failed">
          {pdfError}
        </Alert>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <article className="min-w-0 space-y-4 rounded border border-slate-800 bg-ink-900 p-4">
          <Alert tone="warning" title="Report disclaimer">
            {report.disclaimer}
          </Alert>

          <Card>
        <CardHeader kicker="Report identity" title="Case metadata" icon={FileText} />
        <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4">
          <KeyValue label="Report ID" value={report.report_id} mono />
          <KeyValue label="Report type" value={<Badge value={report.kind} tone={report.kind === 'VERIFICATION' ? 'CYAN' : 'NEUTRAL'} />} />
          <KeyValue label="Created" value={formatDateTime(report.created_at)} />
          <KeyValue label="Snapshot generated" value={formatDateTime(report.generated_at)} />
          {analysis && (
            <>
              <KeyValue label="Analysis job" value={analysis.job_id ?? '—'} mono />
              <KeyValue label="Media type" value={<Badge value={analysis.media_type} tone={analysis.media_type === 'AUDIO' ? 'CYAN' : 'VIOLET'} />} />
              <KeyValue label="Source file" value={analysis.media?.original_filename ?? '—'} />
              <KeyValue label="File SHA-256" value={<span className="break-all font-mono text-[10px]">{analysis.media?.sha256 ?? '—'}</span>} />
            </>
          )}
          {verification && (
            <>
              <KeyValue label="Verification session" value={verification.session_id ?? '—'} mono />
              <KeyValue label="Channel" value={prettyLabel(verification.channel)} />
              <KeyValue label="Method" value={verification.verification_method_label ?? prettyLabel(verification.verification_method)} />
              <KeyValue label="Identity status" value={<Badge value={String(verification.status ?? verification.identity_status ?? 'UNKNOWN')} />} />
            </>
          )}
        </div>
        {linkedJobId && numericJobId(linkedJobId) && (
          <div className="border-t border-slate-800/70 px-5 py-3">
            <button
              type="button"
              onClick={() => navigate(`/${(analysis?.media_type ?? (verification?.linked_audio_job_id === linkedJobId ? 'AUDIO' : 'VIDEO')).toLowerCase()}?job=${numericJobId(linkedJobId)}`)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              Open linked analysis <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </button>
          </div>
        )}
      </Card>

      {verification && (
        <Card>
          <CardHeader
            kicker="Communication verification"
            title="Identity and request assessment"
            icon={BadgeCheck}
            description="Identity status, rule-based request indicators and recommended actions are separate from the media findings below."
            actions={<Badge value={String(verification.status ?? 'UNKNOWN')} />}
          />
          <div className="space-y-5 p-5">
            <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KeyValue label="Claimed identity" value={verification.claimed_identity ?? '—'} />
              <KeyValue label="Identity status" value={<Badge value={String(verification.status ?? 'UNKNOWN')} />} />
              <KeyValue label="Verified at" value={formatDateTime(verification.verified_at)} />
              <KeyValue label="Expires" value={formatDateTime(verification.expires_at)} />
            </dl>
            {verification.verification_note && <p className="text-xs leading-relaxed text-slate-400">{verification.verification_note}</p>}
            {verification.request_text && (
              <div>
                <p className="kicker mb-2">Request text</p>
                <blockquote className="rounded-xl border border-slate-800 bg-ink-950/40 px-4 py-3 text-sm leading-relaxed text-slate-200">{verification.request_text}</blockquote>
              </div>
            )}
            <div className="grid gap-5 lg:grid-cols-2">
              <div>
                <p className="kicker mb-2">Rule-based request indicators</p>
                {Array.isArray(verification.indicator_details) && verification.indicator_details.length > 0 ? (
                  <ul className="space-y-2.5">
                    {verification.indicator_details.map((indicator: any) => (
                      <li key={indicator.code} className="panel-soft p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-medium text-slate-100">{indicator.title}</span>
                          <Badge value={String(indicator.severity ?? 'MEDIUM')} />
                        </div>
                        <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">{indicator.explanation}</p>
                        {Array.isArray(indicator.matched_terms) && indicator.matched_terms.length > 0 && (
                          <p className="mt-1.5 font-mono text-[10px] text-slate-500">Matched: {indicator.matched_terms.join(', ')}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="rounded-lg border border-dashed border-slate-800 px-3 py-3 text-xs text-slate-500">No rule-based indicators were triggered.</p>
                )}
              </div>
              <div>
                <p className="kicker mb-2">Recommended actions</p>
                {Array.isArray(verification.recommended_action) && verification.recommended_action.length > 0 ? (
                  <ol className="space-y-2">
                    {verification.recommended_action.map((action: string, index: number) => (
                      <li key={action} className="flex items-start gap-2.5 rounded-lg border border-slate-800 bg-ink-950/40 p-3">
                        <span className="font-mono text-[11px] text-slate-500">{String(index + 1).padStart(2, '0')}</span>
                        <div>
                          <p className="text-xs font-medium text-slate-100">{ACTION_TITLES[action] ?? prettyLabel(action)}</p>
                          <p className="mt-0.5 font-mono text-[10px] uppercase tracking-wider text-slate-500">{action}</p>
                        </div>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="text-xs text-slate-500">No actions were generated.</p>
                )}
              </div>
            </div>
            {Array.isArray(verification.events) && verification.events.length > 0 && (
              <div>
                <p className="kicker mb-2">Verification event log</p>
                <ul className="space-y-2">
                  {[...verification.events].reverse().map((event: any, index: number) => (
                    <li key={event.id ?? `${event.event_type}-${index}`} className="panel-soft p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] text-cyan-200">{event.event_type}</span>
                        {event.outcome && <Badge value={String(event.outcome)} dot={false} />}
                        <span className="ml-auto font-mono text-[10px] text-slate-600">{formatDateTime(event.created_at)}</span>
                      </div>
                      {event.detail && <p className="mt-1 text-xs leading-relaxed text-slate-400">{event.detail}</p>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Card>
      )}

      <section aria-label="Independent media findings" className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <div className="kicker">Media findings</div>
            <h2 className="text-lg font-semibold text-white">Independent pipeline results</h2>
          </div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-500">Audio</span>
            <Badge value={String(report.media_findings?.audio ?? 'NOT_AVAILABLE')} label={report.media_findings?.audio ?? 'NOT AVAILABLE'} />
            <span className="ml-2 font-mono text-[10px] uppercase tracking-wider text-slate-500">Video</span>
            <Badge value={String(report.media_findings?.video ?? 'NOT_AVAILABLE')} label={report.media_findings?.video ?? 'NOT AVAILABLE'} />
          </div>
        </div>
        <div className="grid gap-5 xl:grid-cols-2">
          <FindingsSection
            title="Audio authenticity findings"
            kind="audio"
            findings={report.audio_findings}
            onOpen={(jobNum) => navigate(`/audio?job=${jobNum}`)}
          />
          <FindingsSection
            title="Video authenticity findings"
            kind="video"
            findings={report.video_findings}
            onOpen={(jobNum) => navigate(`/video?job=${jobNum}`)}
          />
        </div>
      </section>

        <Card>
          <CardHeader
            kicker="Evidence register"
            title={`${report.evidence_references.length} evidence reference${report.evidence_references.length === 1 ? '' : 's'}`}
            icon={ListChecks}
            description="Evidence metadata captured in the report snapshot. Stored artifacts remain private and are available through the evidence explorer."
          />
          <div className="p-5">
            {report.evidence_references.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-800 px-4 py-6 text-center text-xs text-slate-500">No evidence references are attached to this report.</p>
            ) : (
              <div className="table-shell">
                <table className="data-table min-w-[720px]">
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>Job</th>
                      <th>Time</th>
                      <th>Frame</th>
                      <th>Score</th>
                      <th>Description</th>
                      <th>Artifact</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.evidence_references.map((item: any, index: number) => (
                      <tr key={`${item.id ?? index}-${index}`}>
                        <td className="whitespace-nowrap">
                          <Badge value={String(item.type ?? 'EVIDENCE')} tone="NEUTRAL" dot={false} />
                        </td>
                        <td className="font-mono text-[11px] text-slate-400">{item.job_id ?? '—'}</td>
                        <td className="whitespace-nowrap font-mono text-[11px]">{item.start_seconds != null ? `t=${formatSeconds(item.start_seconds)}` : '—'}</td>
                        <td className="font-mono text-[11px]">{item.frame_index ?? '—'}</td>
                        <td className="font-mono text-[11px]">{formatScore(item.score)}</td>
                        <td className="min-w-[200px] text-xs text-slate-400">{item.description ?? '—'}</td>
                        <td>
                          <Badge value={item.has_artifact ? 'STORED' : 'METADATA ONLY'} tone={item.has_artifact ? 'CYAN' : 'NEUTRAL'} dot={false} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>
        </article>

        <aside className="min-w-0 space-y-4">
          <Card>
            <CardHeader kicker="Model provenance" title="Models used in this report" icon={ShieldAlert} />
            <div className="space-y-3 p-5">
              {report.model_information.length === 0 ? (
                <p className="text-xs text-slate-500">No media model output is included in this report.</p>
              ) : (
                report.model_information.map((model: any, index: number) => (
                  <div key={`${model.media_type}-${model.architecture}-${index}`} className="panel-soft p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs uppercase tracking-wider text-cyan-200">{model.media_type}</span>
                      <Badge value={String(model.model_status ?? 'UNKNOWN')} />
                    </div>
                    <p className="mt-2 text-sm font-medium text-slate-100">{model.architecture}</p>
                    <p className="mt-0.5 font-mono text-[11px] text-slate-500">{model.model_version}</p>
                    <dl className="mt-2.5 grid grid-cols-2 gap-2 text-[11px]">
                      <div>
                        <dt className="font-mono text-[9px] uppercase tracking-wider text-slate-600">Low threshold</dt>
                        <dd className="font-mono text-slate-200">{formatScore(model.threshold_low)}</dd>
                      </div>
                      <div>
                        <dt className="font-mono text-[9px] uppercase tracking-wider text-slate-600">High threshold</dt>
                        <dd className="font-mono text-slate-200">{formatScore(model.threshold_high)}</dd>
                      </div>
                    </dl>
                    <p className="mt-2 text-[11px] leading-relaxed text-slate-400">{model.dataset}</p>
                  </div>
                ))
              )}
            </div>
          </Card>

          <Card>
            <CardHeader kicker="Interpretation boundaries" title="Limitations" icon={AlertTriangle} />
            <ul className="space-y-2 p-5 text-xs leading-relaxed text-slate-400">
              {report.limitations.map((item, index) => (
                <li key={index} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-500" aria-hidden />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </Card>
        </aside>
      </div>

      {report.linked_verification_sessions.length > 0 && (
        <Card>
          <CardHeader kicker="Related records" title="Linked verification sessions" icon={History} />
          <div className="p-5">
            <div className="table-shell">
              <table className="data-table min-w-[640px]">
                <thead>
                  <tr>
                    <th>Session</th>
                    <th>Claimed identity</th>
                    <th>Method</th>
                    <th>Status</th>
                    <th className="text-right">Report</th>
                  </tr>
                </thead>
                <tbody>
                  {report.linked_verification_sessions.map((session: any) => (
                    <tr key={session.session_id}>
                      <td className="font-mono text-xs text-cyan-200">{session.session_id}</td>
                      <td>{session.claimed_identity}</td>
                      <td className="text-xs text-slate-400">{prettyLabel(session.verification_method)}</td>
                      <td><Badge value={String(session.status)} /></td>
                      <td className="text-right">
                        {session.report_id ? (
                          <Link to={`/reports/${session.report_id}`} className="inline-flex items-center gap-1 font-mono text-[11px] text-cyan-300 hover:text-cyan-200">
                            {session.report_id} <ArrowRight className="h-3 w-3" aria-hidden />
                          </Link>
                        ) : (
                          <span className="text-xs text-slate-600">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

function ReportsList() {
  const navigate = useNavigate();
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pdfId, setPdfId] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<{ items: ReportSummary[] }>('/reports?limit=100');
      setReports(res.items);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const exportPdf = async (reportId: string) => {
    setPdfError(null);
    setPdfId(reportId);
    try {
      await downloadReportPdf(reportId);
    } catch (err) {
      setPdfError(errorMessage(err));
    } finally {
      setPdfId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Records"
        title="Forensic reports"
        description="Reports capture the evidence snapshot, model provenance, limitations and verification events at the time of review. Export any report as a PDF."
        actions={
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        }
      />

      {error && (
        <Alert tone="danger" title="Could not load reports">
          {error}
        </Alert>
      )}
      {pdfError && (
        <Alert tone="danger" title="PDF export failed">
          {pdfError}
        </Alert>
      )}

      <Card>
        <CardHeader
          kicker="Report register"
          title={`${reports.length} report${reports.length === 1 ? '' : 's'}`}
          icon={FileText}
          description="Analysis jobs and verification sessions each produce their own report. Reports never combine audio and video into one score."
        />
        {loading && reports.length === 0 ? (
          <div className="p-5">
            <LoadingPanel label="Loading reports…" />
          </div>
        ) : reports.length === 0 ? (
          <div className="p-5">
            <EmptyState
              icon={FileText}
              title="No reports yet"
              description="A report is created automatically when an audio or video analysis completes, or when a verification session starts."
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Button size="sm" onClick={() => navigate('/audio')}>
                    Analyze audio
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => navigate('/verification')}>
                    Start verification
                  </Button>
                </div>
              }
            />
          </div>
        ) : (
          <div className="table-shell m-4 border-0">
            <table className="data-table min-w-[820px]">
              <thead>
                <tr>
                  <th>Report</th>
                  <th>Type</th>
                  <th>Title</th>
                  <th>Created</th>
                  <th>Linked record</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((report) => (
                  <tr key={report.id}>
                    <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{report.report_id}</td>
                    <td>
                      <Badge value={report.kind} tone={report.kind === 'VERIFICATION' ? 'CYAN' : 'NEUTRAL'} />
                    </td>
                    <td className="max-w-[320px] truncate" title={report.title}>
                      {report.title}
                    </td>
                    <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(report.created_at)}</td>
                    <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                      {report.analysis_job_id ?? report.verification_session_id ?? '—'}
                    </td>
                    <td>
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="secondary" onClick={() => navigate(`/reports/${report.report_id}`)}>
                          View
                        </Button>
                        <Button size="sm" variant="secondary" icon={Download} loading={pdfId === report.report_id} onClick={() => void exportPdf(report.report_id)}>
                          PDF
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

export function ReportsPage() {
  const { reportId } = useParams<{ reportId?: string }>();
  return reportId ? <ReportDetail reportId={reportId} /> : <ReportsList />;
}
