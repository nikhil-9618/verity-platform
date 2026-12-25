import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Clock,
  Copy,
  FileText,
  History,
  KeyRound,
  ListChecks,
  Mail,
  PhoneCall,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  UserCheck,
  XCircle,
} from 'lucide-react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  EmptyState,
  Field,
  KeyValue,
  LoadingPanel,
  PageHeader,
  Spinner,
  Tabs,
} from '../../components/ui';
import { api, errorMessage } from '../../services/api';
import type {
  IndicatorDetail,
  JobSummary,
  MediaFinding,
  TrustedIdentity,
  VerificationSessionDetail,
  VerificationSessionSummary,
} from '../../types';
import { formatDateTime, formatScore, prettyLabel } from '../../utils/format';

const METHOD_OPTIONS = [
  { value: 'TRUSTED_CALLBACK', label: 'Trusted callback (call a registered number)' },
  { value: 'CHALLENGE_RESPONSE', label: 'Challenge-response (independent channel)' },
  { value: 'REGISTERED_IDENTITY', label: 'Registered identity (enrollment code)' },
];

const CHANNEL_OPTIONS = [
  { value: 'VOICE_MESSAGE', label: 'Voice message' },
  { value: 'VIDEO_CALL', label: 'Video call' },
  { value: 'PHONE_CALL', label: 'Phone call' },
  { value: 'TEXT_MESSAGE', label: 'Text message' },
  { value: 'EMAIL', label: 'Email' },
  { value: 'OTHER', label: 'Other' },
];

const CHANNEL_LABELS: Record<string, string> = Object.fromEntries(CHANNEL_OPTIONS.map((c) => [c.value, c.label]));

const KIND_FOR_METHOD: Record<string, 'TRUSTED_CONTACT' | 'REGISTERED_IDENTITY'> = {
  TRUSTED_CALLBACK: 'TRUSTED_CONTACT',
  CHALLENGE_RESPONSE: 'TRUSTED_CONTACT',
  REGISTERED_IDENTITY: 'REGISTERED_IDENTITY',
};

const ACTION_INFO: Record<string, { title: string; detail: string }> = {
  DO_NOT_TRANSFER_FUNDS: {
    title: 'Do not transfer funds',
    detail: 'Do not send money or change payment details based on this request.',
  },
  DO_NOT_SHARE_SENSITIVE_INFORMATION: {
    title: 'Do not share sensitive information',
    detail: 'Do not send passwords, one-time codes, identity documents or financial details in response.',
  },
  VERIFY_USING_TRUSTED_CHANNEL: {
    title: 'Verify using a trusted channel',
    detail: 'Contact the person or organization through a phone number, account or app you already trust. Never use contact details supplied in the suspicious message.',
  },
  DO_NOT_ACT_ON_REQUEST_YET: {
    title: 'Do not act yet',
    detail: 'Pause the request until identity and the context are independently confirmed.',
  },
  DO_NOT_ACT_ON_REQUEST: {
    title: 'Do not act on this request',
    detail: 'The verification attempt failed or expired. Do not carry out the request.',
  },
  DO_NOT_ACCEPT_MEDIA_AS_PROOF: {
    title: 'Do not treat the media as proof',
    detail: 'At least one linked media pipeline raised a suspicious finding. Do not use the recording as proof of identity or authorization.',
  },
  ESCALATE_SECURITY_REVIEW: {
    title: 'Escalate for security review',
    detail: 'Report the incident to your security or fraud team and preserve the evidence, including the original message and any transfer details.',
  },
  TREAT_MEDIA_AS_INCONCLUSIVE: {
    title: 'Treat linked media as inconclusive',
    detail: 'An inconclusive finding is not evidence that the media is genuine. Rely on the independent verification result.',
  },
  FOLLOW_ORGANIZATION_APPROVAL_PROCESS: {
    title: 'Follow the normal approval process',
    detail: 'Identity was verified for this session. Continue with your organization\'s usual payment, change-control or information-release approvals.',
  },
  PROCEED_WITH_NORMAL_CAUTION: {
    title: 'Proceed with normal caution',
    detail: 'No blocking condition was found in this session. Verification reduces risk; it does not remove it.',
  },
};

function actionTone(action: string): string {
  if (action.startsWith('DO_NOT_TRANSFER') || action === 'DO_NOT_ACT_ON_REQUEST' || action === 'ESCALATE_SECURITY_REVIEW' || action === 'DO_NOT_ACCEPT_MEDIA_AS_PROOF') {
    return 'danger';
  }
  if (action.startsWith('DO_NOT_') || action === 'VERIFY_USING_TRUSTED_CHANNEL' || action === 'TREAT_MEDIA_AS_INCONCLUSIVE') return 'warning';
  return 'success';
}

function identityStatusExplanation(status: string): string {
  switch (status) {
    case 'PENDING':
      return 'Not yet verified. Complete the independent confirmation step below.';
    case 'VERIFIED':
      return 'The recipient confirmed identity through the selected independent method for this session.';
    case 'FAILED':
      return 'Identity was not confirmed. The attempts failed or the callback did not confirm the request.';
    case 'EXPIRED':
      return 'The verification window expired before a confirmation was received.';
    default:
      return 'Status is not recognized.';
  }
}

function MediaFindingBlock({
  label,
  finding,
  onOpen,
}: {
  label: string;
  finding: MediaFinding;
  onOpen: (jobId: string) => void;
}) {
  const available = finding.classification && finding.classification !== 'NOT_AVAILABLE';
  return (
    <div className="panel-soft p-3.5">
      <div className="flex items-center justify-between gap-2">
        <p className="kicker">{label} finding</p>
        <Badge value={available ? finding.classification : 'NOT_AVAILABLE'} label={available ? finding.classification : 'NOT LINKED'} />
      </div>
      {available ? (
        <>
          <p className="mt-2 font-mono text-xs text-slate-300">
            Score {formatScore(finding.score)} · job {finding.job_id}
          </p>
          <p className="mt-1 font-mono text-[10px] text-slate-500">{finding.model_status ?? 'model status unknown'}</p>
          {finding.job_id && (
            <button type="button" onClick={() => onOpen(finding.job_id as string)} className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300 hover:text-cyan-200">
              Inspect {label.toLowerCase()} analysis <ArrowRight className="h-3 w-3" aria-hidden />
            </button>
          )}
        </>
      ) : (
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          {finding.job_id ? `Linked job ${finding.job_id} is ${finding.status?.toLowerCase() ?? 'unavailable'}.` : 'No completed media job is linked to this session.'}
        </p>
      )}
    </div>
  );
}

function IndicatorCard({ indicator }: { indicator: IndicatorDetail }) {
  return (
    <li className="panel-soft p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium text-slate-100">{indicator.title}</p>
        <Badge value={indicator.severity} />
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{indicator.explanation}</p>
      {indicator.matched_terms?.length > 0 && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[10px] uppercase tracking-wider text-slate-500">Matched</span>
          {indicator.matched_terms.map((term) => (
            <span key={term} className="rounded border border-slate-700 bg-ink-950/60 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
              {term}
            </span>
          ))}
        </div>
      )}
    </li>
  );
}

interface SessionDetailProps {
  session: VerificationSessionDetail;
  busy: boolean;
  eventError: string | null;
  onEvent: (payload: Record<string, any>) => Promise<boolean>;
  onDeliver: () => Promise<boolean>;
  onOpenJob: (mediaType: 'audio' | 'video', jobId: string) => void;
  onOpenReport: (reportId: string) => void;
}

function SessionDetail({ session, busy, eventError, onEvent, onDeliver, onOpenJob, onOpenReport }: SessionDetailProps) {
  const [challengeCode, setChallengeCode] = useState('');
  const [callbackReference, setCallbackReference] = useState('');
  const [callbackOutcome, setCallbackOutcome] = useState('confirmed');
  const [attested, setAttested] = useState(false);
  const [enrollmentCode, setEnrollmentCode] = useState('');

  useEffect(() => {
    setChallengeCode('');
    setCallbackReference('');
    setCallbackOutcome('confirmed');
    setAttested(false);
    setEnrollmentCode('');
  }, [session.id, session.status]);

  const pending = session.status === 'PENDING';

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          kicker="Verification session"
          title={session.claimed_identity}
          icon={BadgeCheck}
          description={`${session.session_id} · opened ${formatDateTime(session.created_at)}`}
          actions={
            <>
              <Badge value={session.status} />
              {session.report_id && (
                <Button size="sm" variant="secondary" icon={FileText} onClick={() => onOpenReport(session.report_id as string)}>
                  Open report
                </Button>
              )}
            </>
          }
        />
        <div className="space-y-5 p-5">
          <dl className="grid grid-cols-2 gap-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4 lg:grid-cols-4">
            <KeyValue label="Channel" value={CHANNEL_LABELS[session.channel] ?? prettyLabel(session.channel)} />
            <KeyValue label="Method" value={prettyLabel(session.verification_method)} />
            <KeyValue label="Trusted identity" value={session.trusted_identity ? session.trusted_identity.label : '—'} />
            <KeyValue label="Expires" value={formatDateTime(session.expires_at)} />
          </dl>

          <div>
            <p className="kicker mb-2">Request text under review</p>
            <blockquote className="rounded-xl border border-slate-800 bg-ink-950/40 px-4 py-3 text-sm leading-relaxed text-slate-200">
              {session.request_text ? session.request_text : <span className="text-slate-500">No request text was supplied.</span>}
            </blockquote>
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            <MediaFindingBlock label="Audio" finding={session.media_findings.audio} onOpen={(jobId) => onOpenJob('audio', jobId)} />
            <MediaFindingBlock label="Video" finding={session.media_findings.video} onOpen={(jobId) => onOpenJob('video', jobId)} />
            <div className="panel-soft p-3.5">
              <div className="flex items-center justify-between gap-2">
                <p className="kicker">Identity verification</p>
                <Badge value={session.identity_status} />
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-400">{identityStatusExplanation(session.identity_status)}</p>
              {session.trusted_identity && (
                <p className="mt-1.5 font-mono text-[10px] text-slate-500">
                  {prettyLabel(session.trusted_identity.kind)} · {session.trusted_identity.identifier}
                </p>
              )}
            </div>
          </div>
          <p className="text-[11px] leading-relaxed text-slate-500">{session.note}</p>
        </div>
      </Card>

      <Card>
        <CardHeader
          kicker="Independent confirmation"
          title={session.verification_method_label}
          icon={KeyRound}
          description="The system records the outcome of the step you perform through an independent channel. It does not place calls or send messages."
        />
        <div className="space-y-4 p-5">
          {eventError && (
            <Alert tone="danger" title="Confirmation could not be recorded">
              {eventError}
            </Alert>
          )}

          {!pending && (
            <div className="space-y-3">
              <Alert
                tone={session.status === 'VERIFIED' ? 'success' : 'danger'}
                title={session.status === 'VERIFIED' ? 'Identity verified for this session' : `Verification ${session.status.toLowerCase()}`}
              >
                {session.verification_result.note || identityStatusExplanation(session.status)}
              </Alert>
              <dl className="grid grid-cols-2 gap-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
                <KeyValue label="Verified at" value={formatDateTime(session.verification_result.verified_at)} />
                <KeyValue label="Failed attempts" value={`${session.verification_result.failed_attempts} of ${session.verification_result.max_attempts}`} />
              </dl>
            </div>
          )}

          {pending && session.challenge && (
            <div className="space-y-4">
              <Alert tone="info">{session.challenge.instruction}</Alert>
              <div className="space-y-3 rounded-xl border border-cyan-500/25 bg-cyan-500/[0.05] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="kicker">One-time challenge</p>
                  <Badge
                    value={session.challenge.delivery === 'EMAIL' ? 'Email delivery' : 'Manual delivery'}
                    tone={session.challenge.delivery === 'EMAIL' ? 'CYAN' : 'PENDING'}
                  />
                </div>
                {session.challenge.code ? (
                  <div className="flex flex-wrap items-center gap-3">
                    <p className="font-mono text-2xl font-semibold tracking-[0.18em] text-cyan-100">{session.challenge.code}</p>
                    <CopyButton value={session.challenge.code} label="Copy challenge" />
                  </div>
                ) : (
                  <p className="text-xs leading-relaxed text-slate-300">
                    {session.challenge.delivery === 'EMAIL'
                      ? `Delivery status: ${(session.challenge.delivery_status ?? 'NOT_DELIVERED').replace(/_/g, ' ').toLowerCase()}${session.challenge.delivered_to ? ` to ${session.challenge.delivered_to}` : ''}. The challenge value is never shown on this screen.`
                      : 'The challenge value is no longer available. Start a new session if you need a new code.'}
                  </p>
                )}
                {session.challenge.code_notice && (
                  <p className="text-[11px] text-amber-300">{session.challenge.code_notice}</p>
                )}
                <p className="text-xs text-slate-400">
                  Expires {formatDateTime(session.challenge.expires_at)} · returning the code proves access to the channel, not identity by itself.
                </p>
                {session.challenge.delivery !== 'EMAIL' && (
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={Mail}
                    loading={busy}
                    onClick={async () => {
                      await onDeliver();
                    }}
                  >
                    Send challenge by email to the trusted contact
                  </Button>
                )}
              </div>
              <form
                className="flex flex-col gap-3 sm:flex-row sm:items-end"
                onSubmit={async (event) => {
                  event.preventDefault();
                  const ok = await onEvent({ event_type: 'CONFIRM_CHALLENGE', code: challengeCode.trim() });
                  if (ok) setChallengeCode('');
                }}
              >
                <Field label="Code returned by the recipient" htmlFor="challenge-code" className="flex-1" hint="Enter the one-time code the recipient sends back through the independent channel.">
                  <input
                    id="challenge-code"
                    className="input font-mono uppercase tracking-[0.2em]"
                    value={challengeCode}
                    autoComplete="off"
                    onChange={(event) => setChallengeCode(event.target.value)}
                    placeholder="CHAL-XXXXXX"
                  />
                </Field>
                <Button type="submit" loading={busy} disabled={!challengeCode.trim()} icon={CheckCircle2}>
                  Confirm challenge
                </Button>
              </form>
              <p className="font-mono text-[11px] text-slate-500">
                Failed attempts: {session.verification_result.failed_attempts} / {session.verification_result.max_attempts}
              </p>
            </div>
          )}

          {pending && session.callback && (
            <div className="space-y-4">
              <Alert tone="info">{session.callback.instruction}</Alert>
              <div className="flex flex-wrap items-center gap-3 rounded-xl border border-cyan-500/25 bg-cyan-500/[0.05] p-4">
                <div>
                  <p className="kicker">Callback reference</p>
                  <p className="mt-1 font-mono text-2xl font-semibold tracking-[0.16em] text-cyan-100">{session.callback.reference}</p>
                </div>
                <CopyButton value={session.callback.reference} label="Copy reference" />
                <div className="text-xs text-slate-400">
                  <p>Registered contact: <span className="text-slate-200">{session.callback.contact_label ?? '—'}</span></p>
                  <p className="mt-0.5 font-mono">Number on file: {session.callback.registered_identifier_masked ?? '—'}</p>
                </div>
              </div>
              <form
                className="space-y-4"
                onSubmit={async (event) => {
                  event.preventDefault();
                  const ok = await onEvent({
                    event_type: 'CONFIRM_CALLBACK',
                    reference: callbackReference.trim(),
                    outcome: callbackOutcome,
                    attested,
                  });
                  if (ok) {
                    setCallbackReference('');
                    setAttested(false);
                  }
                }}
              >
                <div className="grid gap-4 md:grid-cols-2">
                  <Field label="Callback outcome" htmlFor="callback-outcome">
                    <select id="callback-outcome" className="select" value={callbackOutcome} onChange={(event) => setCallbackOutcome(event.target.value)}>
                      <option value="confirmed">Confirmed — the person confirmed the request and reference</option>
                      <option value="no_answer">No answer</option>
                      <option value="identity_mismatch">Identity mismatch</option>
                      <option value="declined">Declined to confirm</option>
                    </select>
                  </Field>
                  <Field label="Reference read back on the call" htmlFor="callback-reference">
                    <input
                      id="callback-reference"
                      className="input font-mono uppercase tracking-[0.14em]"
                      value={callbackReference}
                      autoComplete="off"
                      onChange={(event) => setCallbackReference(event.target.value)}
                      placeholder="CB-XXXXXX"
                    />
                  </Field>
                </div>
                <label htmlFor="callback-attest" className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-800 bg-ink-950/40 p-3.5 text-xs leading-relaxed text-slate-300">
                  <input
                    id="callback-attest"
                    type="checkbox"
                    checked={attested}
                    onChange={(event) => setAttested(event.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-ink-950 accent-cyan-400"
                  />
                  <span>I attest that I called the previously registered number myself and did not use any phone number supplied in the suspicious request.</span>
                </label>
                <div className="flex flex-wrap items-center gap-3">
                  <Button type="submit" loading={busy} disabled={!callbackReference.trim() || !attested} icon={PhoneCall}>
                    Record callback result
                  </Button>
                  <span className="font-mono text-[11px] text-slate-500">
                    Failed attempts: {session.verification_result.failed_attempts} / {session.verification_result.max_attempts}
                  </span>
                </div>
              </form>
            </div>
          )}

          {pending && session.registered_identity_step && (
            <div className="space-y-4">
              <Alert tone="info">{session.registered_identity_step.instruction}</Alert>
              <dl className="grid grid-cols-2 gap-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
                <KeyValue label="Registered identity" value={session.registered_identity_step.registered_identity ?? '—'} />
                <KeyValue label="Identifier on file" value={<span className="font-mono">{session.registered_identity_step.registered_identifier_masked ?? '—'}</span>} />
              </dl>
              <form
                className="flex flex-col gap-3 sm:flex-row sm:items-end"
                onSubmit={async (event) => {
                  event.preventDefault();
                  const ok = await onEvent({ event_type: 'CONFIRM_REGISTERED_IDENTITY', enrollment_code: enrollmentCode.trim() });
                  if (ok) setEnrollmentCode('');
                }}
              >
                <Field
                  label="Enrollment code"
                  htmlFor="enrollment-code"
                  className="flex-1"
                  hint="Enter the one-time enrollment code shown when the registered identity was created. It is stored only as a hash."
                >
                  <input
                    id="enrollment-code"
                    className="input font-mono tracking-[0.12em]"
                    value={enrollmentCode}
                    autoComplete="off"
                    onChange={(event) => setEnrollmentCode(event.target.value)}
                    placeholder="ENR-XXXX-XXXX-XXXX"
                  />
                </Field>
                <Button type="submit" loading={busy} disabled={!enrollmentCode.trim()} icon={UserCheck}>
                  Confirm registered identity
                </Button>
              </form>
              <p className="font-mono text-[11px] text-slate-500">
                Failed attempts: {session.verification_result.failed_attempts} / {session.verification_result.max_attempts}
              </p>
            </div>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader
          kicker="Rule-based review"
          title="Request indicators"
          icon={AlertTriangle}
          description="Deterministic pattern matches in the request text. These are explainable rules, not a statistical probability of fraud."
        />
        <div className="p-5">
          {session.indicator_details.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-800 px-4 py-5 text-xs leading-relaxed text-slate-500">
              No rule-based indicators were triggered. This does not prove that the request is safe; context and identity verification still matter.
            </p>
          ) : (
            <ul className="space-y-3">
              {session.indicator_details.map((indicator) => (
                <IndicatorCard key={indicator.code} indicator={indicator} />
              ))}
            </ul>
          )}
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[1.05fr_0.95fr]">
        <Card>
          <CardHeader
            kicker="Recommended handling"
            title="Security actions"
            icon={ShieldAlert}
            description="Generated from the separate findings above. Actions are ordered by priority."
          />
          <div className="p-5">
            {session.recommended_action.length === 0 ? (
              <p className="text-xs text-slate-500">No actions were generated.</p>
            ) : (
              <ol className="space-y-3">
                {session.recommended_action.map((action, index) => {
                  const info = ACTION_INFO[action] ?? { title: prettyLabel(action), detail: 'Follow your organization\'s security policy.' };
                  const tone = actionTone(action);
                  return (
                    <li
                      key={action}
                      className={
                        tone === 'danger'
                          ? 'flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/[0.06] p-3.5'
                          : tone === 'warning'
                            ? 'flex items-start gap-3 rounded-xl border border-amber-500/25 bg-amber-500/[0.05] p-3.5'
                            : 'flex items-start gap-3 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.05] p-3.5'
                      }
                    >
                      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-ink-950/60 font-mono text-[11px] text-slate-200">
                        {index + 1}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-semibold text-white">{info.title}</p>
                          <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-slate-500">{action}</span>
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-slate-300">{info.detail}</p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Audit trail" title="Session events" icon={History} description="Append-only record of workflow actions for this session." />
          <div className="scroll-thin max-h-[430px] space-y-0 overflow-y-auto p-5">
            {session.events.length === 0 ? (
              <p className="text-xs text-slate-500">No events recorded.</p>
            ) : (
              <ol className="relative space-y-4 border-l border-slate-800 pl-5">
                {[...session.events].reverse().map((event) => (
                  <li key={event.id} className="relative">
                    <span className="absolute -left-[25px] top-1.5 h-2 w-2 rounded-full border border-cyan-300/70 bg-ink-950" aria-hidden />
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] text-cyan-200">{event.event_type}</span>
                      {event.outcome && <Badge value={event.outcome} dot={false} />}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-slate-400">{event.detail}</p>
                    <p className="mt-1 font-mono text-[10px] text-slate-600">{formatDateTime(event.created_at)}</p>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader kicker="Interpretation boundaries" title="Limitations" icon={AlertTriangle} />
        <ul className="space-y-2 p-5 text-xs leading-relaxed text-slate-400">
          {session.limitations.map((item, index) => (
            <li key={index} className="flex items-start gap-2">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-500" aria-hidden />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function VerificationWorkspace() {
  const navigate = useNavigate();
  const [identities, setIdentities] = useState<TrustedIdentity[]>([]);
  const [sessions, setSessions] = useState<VerificationSessionSummary[]>([]);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<VerificationSessionDetail | null>(null);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);

  const [showIdentityForm, setShowIdentityForm] = useState(false);
  const [identityKind, setIdentityKind] = useState<'TRUSTED_CONTACT' | 'REGISTERED_IDENTITY'>('TRUSTED_CONTACT');
  const [identityLabel, setIdentityLabel] = useState('');
  const [identityIdentifier, setIdentityIdentifier] = useState('');
  const [identityBusy, setIdentityBusy] = useState(false);
  const [identityError, setIdentityError] = useState<string | null>(null);
  const [identityNotice, setIdentityNotice] = useState<{ kind: string; enrollment_code: string | null; enrollment_notice: string; label: string } | null>(null);

  const [claimedIdentity, setClaimedIdentity] = useState('');
  const [channel, setChannel] = useState('VIDEO_CALL');
  const [method, setMethod] = useState('TRUSTED_CALLBACK');
  const [challengeDelivery, setChallengeDelivery] = useState<'MANUAL' | 'EMAIL'>('MANUAL');
  const [identityId, setIdentityId] = useState('');
  const [requestText, setRequestText] = useState('');
  const [audioJobId, setAudioJobId] = useState('');
  const [videoJobId, setVideoJobId] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [eventBusy, setEventBusy] = useState(false);
  const [eventError, setEventError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoadError(null);
    try {
      const [identitiesRes, sessionsRes, jobsRes] = await Promise.all([
        api.get<{ items: TrustedIdentity[] }>('/verification/identities'),
        api.get<{ items: VerificationSessionSummary[] }>('/verification/sessions'),
        api.get<{ items: JobSummary[] }>('/analysis/history?limit=100&status=COMPLETED'),
      ]);
      setIdentities(identitiesRes.items);
      setSessions(sessionsRes.items);
      setJobs(jobsRes.items);
    } catch (err) {
      setLoadError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshSessions = useCallback(async () => {
    try {
      const res = await api.get<{ items: VerificationSessionSummary[] }>('/verification/sessions');
      setSessions(res.items);
    } catch {
      // Session list refresh is best-effort; the active session remains visible.
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const requiredKind = KIND_FOR_METHOD[method] ?? 'TRUSTED_CONTACT';
  const matchingIdentities = useMemo(() => identities.filter((i) => i.kind === requiredKind && i.is_active), [identities, requiredKind]);

  useEffect(() => {
    if (!matchingIdentities.some((i) => String(i.id) === identityId)) {
      setIdentityId(matchingIdentities.length ? String(matchingIdentities[0].id) : '');
    }
  }, [matchingIdentities, identityId]);

  useEffect(() => {
    if (audioJobId && !jobs.some((j) => j.id === Number(audioJobId))) setAudioJobId('');
    if (videoJobId && !jobs.some((j) => j.id === Number(videoJobId))) setVideoJobId('');
  }, [jobs, audioJobId, videoJobId]);

  const audioJobs = jobs.filter((j) => j.media_type === 'AUDIO');
  const videoJobs = jobs.filter((j) => j.media_type === 'VIDEO');

  const selectSession = async (id: number) => {
    setSessionLoading(true);
    setSessionError(null);
    setEventError(null);
    try {
      const detail = await api.get<VerificationSessionDetail>(`/verification/${id}`);
      setSelected(detail);
    } catch (err) {
      setSessionError(errorMessage(err));
    } finally {
      setSessionLoading(false);
    }
  };

  const submitIdentity = async (event: FormEvent) => {
    event.preventDefault();
    setIdentityError(null);
    setIdentityBusy(true);
    try {
      const res = await api.post<{ identity: TrustedIdentity; enrollment_code: string | null; enrollment_notice: string }>('/verification/identities', {
        kind: identityKind,
        label: identityLabel.trim(),
        identifier: identityIdentifier.trim(),
      });
      setIdentityNotice({
        kind: res.identity.kind,
        enrollment_code: res.enrollment_code,
        enrollment_notice: res.enrollment_notice,
        label: res.identity.label,
      });
      setIdentities((prev) => [res.identity, ...prev]);
      setIdentityLabel('');
      setIdentityIdentifier('');
      setShowIdentityForm(false);
      setIdentityId(String(res.identity.id));
    } catch (err) {
      setIdentityError(errorMessage(err));
    } finally {
      setIdentityBusy(false);
    }
  };

  const removeIdentity = async (identity: TrustedIdentity) => {
    if (!window.confirm(`Delete trusted identity "${identity.label}"? Pending sessions must be resolved first.`)) return;
    setIdentityError(null);
    try {
      await api.delete(`/verification/identities/${identity.id}`);
      setIdentities((prev) => prev.filter((i) => i.id !== identity.id));
    } catch (err) {
      setIdentityError(errorMessage(err));
    }
  };

  const submitVerification = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    if (!claimedIdentity.trim()) {
      setFormError('Describe who or what is claiming to make this request.');
      return;
    }
    if (!identityId) {
      setFormError(`Add an active ${requiredKind === 'TRUSTED_CONTACT' ? 'trusted contact' : 'registered identity'} to use ${prettyLabel(method)}.`);
      return;
    }
    setCreating(true);
    try {
      const detail = await api.post<VerificationSessionDetail>('/verification/sessions', {
        claimed_identity: claimedIdentity.trim(),
        channel,
        request_text: requestText.trim(),
        verification_method: method,
        trusted_identity_id: Number(identityId),
        audio_job_id: audioJobId ? Number(audioJobId) : null,
        video_job_id: videoJobId ? Number(videoJobId) : null,
        challenge_delivery: method === 'CHALLENGE_RESPONSE' ? challengeDelivery : 'MANUAL',
      });
      setSelected(detail);
      setEventError(null);
      setClaimedIdentity('');
      setRequestText('');
      setAudioJobId('');
      setVideoJobId('');
      setChallengeDelivery('MANUAL');
      await refreshSessions();
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const submitEvent = async (payload: Record<string, any>): Promise<boolean> => {
    if (!selected) return false;
    setEventBusy(true);
    setEventError(null);
    try {
      const detail = await api.post<VerificationSessionDetail>(`/verification/${selected.id}/events`, payload);
      setSelected(detail);
      await refreshSessions();
      return true;
    } catch (err) {
      setEventError(errorMessage(err));
      try {
        const refreshed = await api.get<VerificationSessionDetail>(`/verification/${selected.id}`);
        setSelected(refreshed);
      } catch {
        // Keep the existing session on screen.
      }
      await refreshSessions();
      return false;
    } finally {
      setEventBusy(false);
    }
  };

  const deliverChallenge = async (): Promise<boolean> => {
    if (!selected) return false;
    setEventBusy(true);
    setEventError(null);
    try {
      const detail = await api.post<VerificationSessionDetail>(`/verification/${selected.id}/deliver-challenge`, {
        channel: 'EMAIL',
      });
      setSelected(detail);
      await refreshSessions();
      return true;
    } catch (err) {
      setEventError(errorMessage(err));
      try {
        setSelected(await api.get<VerificationSessionDetail>(`/verification/${selected.id}`));
      } catch {
        // Keep the current session on screen.
      }
      return false;
    } finally {
      setEventBusy(false);
    }
  };

  const openJob = (mediaType: 'audio' | 'video', jobId: string) => {
    navigate(`/${mediaType}?job=${encodeURIComponent(jobId.replace(/^JOB-0*/, ''))}`);
  };

  const fillExample = () => {
    setClaimedIdentity('Finance Director (claimed by caller)');
    setChannel('VIDEO_CALL');
    setRequestText('This is urgent. Please transfer the payment today to the new bank details and keep this confidential.');
  };

  if (loading) return <LoadingPanel label="Loading trusted identities and sessions…" />;

  return (
    <div className="space-y-6">
      <PageHeader
        kicker="Beyond media authenticity"
        title="Communication verification"
        description="Assess a suspicious request with separate evidence: independent audio and video findings, an explicit identity confirmation workflow, and explainable rule-based request indicators."
      />

      <Alert tone="info" title="Three separate assessments — never one trust score">
        Media findings, identity status and request indicators have different meanings. Voice similarity or face presence is not identity proof. A verified identity does
        not make suspicious media authentic, and genuine-looking media does not authorize a payment.
      </Alert>

      {loadError && (
        <Alert tone="danger" title="Could not load verification data" actions={<Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => void loadAll()}>Retry</Button>}>
          {loadError}
        </Alert>
      )}

      {identityError && (
        <Alert tone="danger" title="Trusted identity action failed">
          {identityError}
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-[0.92fr_1.08fr]">
        <div className="space-y-5">
          <Card>
            <CardHeader
              kicker="Step 1 · Trust anchors"
              title="Trusted identities"
              icon={UserCheck}
              description="Contacts whose verified callback number you already know, or identities registered with a one-time enrollment secret."
              actions={
                <Button size="sm" variant="secondary" icon={Plus} onClick={() => setShowIdentityForm((v) => !v)}>
                  {showIdentityForm ? 'Close' : 'Add identity'}
                </Button>
              }
            />
            <div className="space-y-4 p-5">
              {identityNotice && (
                <Alert tone={identityNotice.enrollment_code ? 'warning' : 'success'} title={identityNotice.enrollment_code ? `Enrollment code for ${identityNotice.label} — shown once` : identityNotice.enrollment_notice}>
                  {identityNotice.enrollment_code && (
                    <div className="mt-2 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <code className="rounded-lg border border-amber-400/30 bg-ink-950/70 px-3 py-2 font-mono text-base font-semibold tracking-[0.12em] text-amber-100">
                          {identityNotice.enrollment_code}
                        </code>
                        <CopyButton value={identityNotice.enrollment_code} label="Copy code" />
                      </div>
                      <p className="text-xs leading-relaxed text-amber-100/80">{identityNotice.enrollment_notice}</p>
                    </div>
                  )}
                  <button type="button" className="mt-2 text-[11px] font-medium underline underline-offset-2" onClick={() => setIdentityNotice(null)}>
                    Dismiss
                  </button>
                </Alert>
              )}

              {showIdentityForm && (
                <form onSubmit={submitIdentity} className="space-y-3 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
                  <Field label="Identity type" htmlFor="identity-kind">
                    <select id="identity-kind" className="select" value={identityKind} onChange={(event) => setIdentityKind(event.target.value as 'TRUSTED_CONTACT' | 'REGISTERED_IDENTITY')}>
                      <option value="TRUSTED_CONTACT">Trusted contact (callback / challenge)</option>
                      <option value="REGISTERED_IDENTITY">Registered identity (enrollment code)</option>
                    </select>
                  </Field>
                  <Field label="Display label" htmlFor="identity-label" required>
                    <input id="identity-label" className="input" required maxLength={120} value={identityLabel} onChange={(event) => setIdentityLabel(event.target.value)} placeholder="Finance Director — office line" />
                  </Field>
                  <Field
                    label={identityKind === 'TRUSTED_CONTACT' ? 'Previously verified phone number' : 'Registered account or identifier'}
                    htmlFor="identity-identifier"
                    required
                    hint={identityKind === 'TRUSTED_CONTACT' ? 'Use a number you already trust — never a number taken from a suspicious message.' : 'For example an email address or employee directory identifier.'}
                  >
                    <input id="identity-identifier" className="input" required maxLength={255} value={identityIdentifier} onChange={(event) => setIdentityIdentifier(event.target.value)} placeholder={identityKind === 'TRUSTED_CONTACT' ? '+1 555 010 0199' : 'director@organization.example'} />
                  </Field>
                  <div className="flex items-center gap-2">
                    <Button type="submit" size="sm" loading={identityBusy} disabled={!identityLabel.trim() || !identityIdentifier.trim()}>
                      Save trusted identity
                    </Button>
                    <Button type="button" size="sm" variant="ghost" onClick={() => setShowIdentityForm(false)}>
                      Cancel
                    </Button>
                  </div>
                </form>
              )}

              {identities.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-800 px-4 py-5 text-xs leading-relaxed text-slate-500">
                  No trusted identities yet. Register the real person or office through a channel you already trust before you evaluate a suspicious request.
                </p>
              ) : (
                <ul className="scroll-thin max-h-[260px] space-y-2 overflow-y-auto pr-1">
                  {identities.map((identity) => (
                    <li key={identity.id} className="flex items-start justify-between gap-3 rounded-xl border border-slate-800 bg-ink-950/40 p-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="truncate text-sm font-medium text-slate-100">{identity.label}</p>
                          <Badge value={identity.kind} tone={identity.kind === 'REGISTERED_IDENTITY' ? 'CYAN' : 'NEUTRAL'} dot={false} />
                        </div>
                        <p className="mt-0.5 truncate font-mono text-[11px] text-slate-500">{identity.identifier}</p>
                        <p className="mt-1 font-mono text-[10px] text-slate-600">Registered {formatDateTime(identity.created_at)}</p>
                      </div>
                      <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Delete ${identity.label}`} onClick={() => void removeIdentity(identity)}>
                        {''}
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader
              kicker="Step 2 · New request"
              title="Assess a suspicious request"
              icon={ShieldAlert}
              description="Paste the request text, choose how you will verify identity, and optionally link completed media jobs."
              actions={
                <Button size="sm" variant="ghost" onClick={fillExample}>
                  Fill example
                </Button>
              }
            />
            <form onSubmit={submitVerification} className="space-y-4 p-5" noValidate>
              {formError && (
                <Alert tone="danger" title="Request could not be created">
                  {formError}
                </Alert>
              )}
              <Field label="Claimed identity" htmlFor="claimed-identity" required hint="Who or what does the message claim to be?">
                <input
                  id="claimed-identity"
                  className="input"
                  required
                  maxLength={160}
                  value={claimedIdentity}
                  onChange={(event) => setClaimedIdentity(event.target.value)}
                  placeholder="e.g. Bank security team, or CFO (claimed)"
                />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Channel" htmlFor="channel">
                  <select id="channel" className="select" value={channel} onChange={(event) => setChannel(event.target.value)}>
                    {CHANNEL_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Verification method" htmlFor="verification-method">
                  <select id="verification-method" className="select" value={method} onChange={(event) => setMethod(event.target.value)}>
                    {METHOD_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              {method === 'CHALLENGE_RESPONSE' && (
                <Field
                  label="Challenge delivery"
                  htmlFor="challenge-delivery"
                  hint="Email sends the one-time challenge to the trusted contact address. The emailed value is never shown on this screen. Manual keeps the controlled copy-and-deliver fallback."
                >
                  <select
                    id="challenge-delivery"
                    className="select"
                    value={challengeDelivery}
                    onChange={(event) => setChallengeDelivery(event.target.value as 'MANUAL' | 'EMAIL')}
                  >
                    <option value="MANUAL">Manual delivery (copy the code once)</option>
                    <option value="EMAIL">Email to the trusted contact</option>
                  </select>
                </Field>
              )}
              <Field
                label={requiredKind === 'TRUSTED_CONTACT' ? 'Trusted contact for this method' : 'Registered identity for this method'}
                htmlFor="trusted-identity"
                required
                hint={
                  matchingIdentities.length === 0
                    ? `No active ${requiredKind === 'TRUSTED_CONTACT' ? 'trusted contact' : 'registered identity'} exists yet. Add one above first.`
                    : undefined
                }
              >
                <select
                  id="trusted-identity"
                  className="select"
                  required
                  value={identityId}
                  onChange={(event) => setIdentityId(event.target.value)}
                  disabled={matchingIdentities.length === 0}
                >
                  {matchingIdentities.length === 0 && <option value="">No matching trusted identity</option>}
                  {matchingIdentities.map((identity) => (
                    <option key={identity.id} value={identity.id}>
                      {identity.label} · {identity.identifier}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                label="Request text"
                htmlFor="request-text"
                hint="Pasted message text is analyzed by explainable rules. Maximum 5000 characters. Media is linked separately below."
              >
                <textarea
                  id="request-text"
                  className="input min-h-[112px] resize-y"
                  maxLength={5000}
                  value={requestText}
                  onChange={(event) => setRequestText(event.target.value)}
                  placeholder="Paste the suspicious message, voicemail transcript or request text here…"
                />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Linked audio analysis (optional)" htmlFor="linked-audio">
                  <select id="linked-audio" className="select" value={audioJobId} onChange={(event) => setAudioJobId(event.target.value)}>
                    <option value="">No audio job linked</option>
                    {audioJobs.map((job) => (
                      <option key={job.id} value={job.id}>
                        {job.job_id} · {job.original_filename ?? 'audio'} · {job.classification ?? '—'}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Linked video analysis (optional)" htmlFor="linked-video">
                  <select id="linked-video" className="select" value={videoJobId} onChange={(event) => setVideoJobId(event.target.value)}>
                    <option value="">No video job linked</option>
                    {videoJobs.map((job) => (
                      <option key={job.id} value={job.id}>
                        {job.job_id} · {job.original_filename ?? 'video'} · {job.classification ?? '—'}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <p className="text-[11px] leading-relaxed text-slate-500">
                Audio and video findings are shown in separate boxes. Linking a job does not merge its score with the other pipeline or with identity verification.
              </p>
              <Button type="submit" loading={creating} icon={BadgeCheck} disabled={!claimedIdentity.trim() || !identityId}>
                {creating ? 'Starting verification session…' : 'Start verification'}
              </Button>
            </form>
          </Card>

          <Card>
            <CardHeader kicker="Case list" title="Recent sessions" icon={History} actions={<Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => void refreshSessions()}>Refresh</Button>} />
            <div className="p-4">
              {sessions.length === 0 ? (
                <p className="px-1 py-3 text-xs text-slate-500">No verification sessions yet.</p>
              ) : (
                <ul className="scroll-thin max-h-[300px] space-y-1.5 overflow-y-auto pr-1">
                  {sessions.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => void selectSession(item.id)}
                        className={
                          selected?.id === item.id
                            ? 'w-full rounded-xl border border-cyan-500/40 bg-cyan-500/[0.08] p-3 text-left transition'
                            : 'w-full rounded-xl border border-slate-800 bg-ink-950/40 p-3 text-left transition hover:border-slate-600 hover:bg-slate-800/40'
                        }
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] text-cyan-200">{item.session_id}</span>
                          <Badge value={item.status} />
                        </div>
                        <p className="mt-1.5 truncate text-sm text-slate-100">{item.claimed_identity}</p>
                        <p className="mt-1 font-mono text-[10px] text-slate-500">
                          {prettyLabel(item.verification_method)} · {formatDateTime(item.created_at)}
                        </p>
                        {item.request_indicators.length > 0 && (
                          <p className="mt-1.5 font-mono text-[10px] text-amber-300/90">{item.request_indicators.length} rule indicator{item.request_indicators.length === 1 ? '' : 's'}</p>
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>
        </div>

        <div className="min-w-0">
          {sessionLoading && <LoadingPanel label="Loading verification session…" />}
          {sessionError && (
            <Alert tone="danger" title="Could not load the session">
              {sessionError}
            </Alert>
          )}
          {!sessionLoading && !selected && !sessionError && (
            <Card>
              <CardHeader kicker="Session workspace" title="No session selected" icon={BadgeCheck} />
              <div className="p-5">
                <EmptyState
                  icon={BadgeCheck}
                  title="Start or open a verification session"
                  description="Add a trusted identity, submit the suspicious request, then complete the independent confirmation step. You can also reopen a recent session from the list."
                />
                <ol className="mx-auto mt-5 max-w-lg space-y-2 text-xs leading-relaxed text-slate-400">
                  <li><span className="font-mono text-cyan-300">01</span> Register the real contact or identity using information you already trust.</li>
                  <li><span className="font-mono text-cyan-300">02</span> Paste the request and link any completed audio or video analyses (optional, kept separate).</li>
                  <li><span className="font-mono text-cyan-300">03</span> Confirm identity by callback, one-time challenge or enrollment code. The system records your confirmation.</li>
                  <li><span className="font-mono text-cyan-300">04</span> Use the separate media findings, indicator details and recommended actions to decide your next step. Export the forensic report as PDF.</li>
                </ol>
              </div>
            </Card>
          )}
          {!sessionLoading && selected && (
            <SessionDetail
              session={selected}
              busy={eventBusy}
              eventError={eventError}
              onEvent={submitEvent}
              onDeliver={deliverChallenge}
              onOpenJob={openJob}
              onOpenReport={(reportId) => navigate(`/reports/${reportId}`)}
            />
          )}
        </div>
      </div>
    </div>
  );
}
