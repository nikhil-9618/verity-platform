import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Activity,
  CheckCircle2,
  Database,
  KeyRound,
  LockKeyhole,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserCheck,
  Users,
  XCircle,
} from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Field, KeyValue, LoadingPanel, PageHeader, Tabs } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { ModelsPage } from './ModelsPage';
import { api, errorMessage } from '../services/api';
import type { AuditEntry, MediaFile } from '../types';
import { formatBytes, formatDateTime, formatSeconds, prettyLabel } from '../utils/format';

interface AdminUser {
  id: number;
  email: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
}

export function SettingsPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get('tab') === 'models' ? 'models' : 'account';

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [pwdBusy, setPwdBusy] = useState(false);

  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditLoading, setAuditLoading] = useState(true);
  const [auditError, setAuditError] = useState<string | null>(null);

  const [media, setMedia] = useState<MediaFile[]>([]);
  const [mediaLoading, setMediaLoading] = useState(true);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [retentionDays, setRetentionDays] = useState<number | null>(null);

  const [adminUsers, setAdminUsers] = useState<AdminUser[]>([]);
  const [adminError, setAdminError] = useState<string | null>(null);
  const [adminBusy, setAdminBusy] = useState<number | null>(null);
  const [roleDrafts, setRoleDrafts] = useState<Record<number, string>>({});
  const [chain, setChain] = useState<{ valid: boolean; entries: number; first_invalid_id: number | null } | null>(null);
  const [chainBusy, setChainBusy] = useState(false);

  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    setAuditError(null);
    try {
      const res = await api.get<{ items: AuditEntry[] }>('/auth/audit?limit=25');
      setAudit(res.items);
    } catch (err) {
      setAuditError(errorMessage(err));
    } finally {
      setAuditLoading(false);
    }
  }, []);

  const loadMedia = useCallback(async () => {
    setMediaLoading(true);
    setMediaError(null);
    try {
      const res = await api.get<{ items: MediaFile[]; retention_days?: number }>('/media?limit=100');
      setMedia(res.items);
      setRetentionDays(res.retention_days ?? null);
    } catch (err) {
      setMediaError(errorMessage(err));
    } finally {
      setMediaLoading(false);
    }
  }, []);

  const loadAdmin = useCallback(async () => {
    if (user?.role !== 'ADMIN') return;
    setAdminError(null);
    try {
      const [usersRes, chainRes] = await Promise.all([
        api.get<{ items: AdminUser[] }>('/admin/users'),
        api.get<{ valid: boolean; entries: number; first_invalid_id: number | null }>('/admin/audit/verify'),
      ]);
      setAdminUsers(usersRes.items);
      setRoleDrafts(Object.fromEntries(usersRes.items.map((u) => [u.id, u.role])));
      setChain(chainRes);
    } catch (err) {
      setAdminError(errorMessage(err));
    }
  }, [user?.role]);

  useEffect(() => {
    void loadAudit();
    void loadMedia();
    void loadAdmin();
  }, [loadAudit, loadMedia, loadAdmin]);

  const changePassword = async (event: FormEvent) => {
    event.preventDefault();
    setPwdError(null);
    if (newPassword !== confirmPassword) {
      setPwdError('New passwords do not match.');
      return;
    }
    setPwdBusy(true);
    try {
      await api.post('/auth/password', { current_password: currentPassword, new_password: newPassword });
      await logout();
      navigate('/login', { replace: true, state: { notice: 'Password changed. All sessions were signed out. Sign in with your new password.' } });
    } catch (err) {
      setPwdError(errorMessage(err));
    } finally {
      setPwdBusy(false);
    }
  };

  const deleteMedia = async (item: MediaFile) => {
    if (!window.confirm(`Delete "${item.original_filename}" and its derived results and evidence? This cannot be undone.`)) return;
    setDeletingId(item.id);
    setMediaError(null);
    try {
      await api.delete(`/media/${item.id}`);
      setMedia((prev) => prev.filter((m) => m.id !== item.id));
    } catch (err) {
      setMediaError(errorMessage(err));
    } finally {
      setDeletingId(null);
    }
  };

  const saveRole = async (target: AdminUser) => {
    const newRole = roleDrafts[target.id];
    if (!newRole || newRole === target.role) return;
    setAdminBusy(target.id);
    setAdminError(null);
    try {
      await api.patch(`/admin/users/${target.id}/role`, { role: newRole });
      await loadAdmin();
    } catch (err) {
      setAdminError(errorMessage(err));
    } finally {
      setAdminBusy(null);
    }
  };

  const verifyChain = async () => {
    setChainBusy(true);
    setAdminError(null);
    try {
      const res = await api.get<{ valid: boolean; entries: number; first_invalid_id: number | null }>('/admin/audit/verify');
      setChain(res);
    } catch (err) {
      setAdminError(errorMessage(err));
    } finally {
      setChainBusy(false);
    }
  };

  const roleTone = user?.role === 'ADMIN' ? 'VIOLET' : user?.role === 'ANALYST' ? 'CYAN' : 'NEUTRAL';

  return (
    <div className="space-y-4">
      <PageHeader
        kicker="System"
        title="Settings"
      />

      <Tabs
        tabs={[
          { id: 'account', label: 'Account & Security' },
          { id: 'models', label: 'Model Performance' },
        ]}
        active={tab}
        onChange={(next) => setSearchParams(next === 'models' ? { tab: 'models' } : {})}
      />

      {tab === 'models' ? (
        <ModelsPage embedded />
      ) : (
      <>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader kicker="Account" title="Profile and role" icon={UserCheck} />
          <div className="space-y-4 p-5">
            <dl className="grid grid-cols-2 gap-4 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
              <KeyValue label="Full name" value={user?.full_name || '—'} />
              <KeyValue label="Email" value={user?.email ?? '—'} />
              <KeyValue
                label="Email verified"
                value={
                  <Badge
                    value={user?.email_verified ? 'VERIFIED' : 'NOT VERIFIED'}
                    tone={user?.email_verified ? 'VERIFIED' : 'PENDING'}
                  />
                }
              />
              <KeyValue label="Role" value={<Badge value={user?.role ?? 'VIEWER'} tone={roleTone} />} />
              <KeyValue label="Account created" value={formatDateTime(user?.created_at)} />
            </dl>
            <p className="text-xs leading-relaxed text-slate-400">
              {user?.role === 'ADMIN'
                ? 'Administrators can manage user roles, verify the audit chain and use every analysis and verification feature.'
                : user?.role === 'ANALYST'
                  ? 'Analysts can upload and analyze media, run verification workflows and start consent-gated live sessions.'
                  : 'Viewers have read-only access to their own records. Uploads, analysis and live capture are disabled for this role.'}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                onClick={async () => {
                  await logout();
                  navigate('/login', { replace: true });
                }}
              >
                Sign out of this session
              </Button>
              <Button
                variant="ghost"
                onClick={async () => {
                  await logout();
                  navigate('/forgot-password', { replace: true });
                }}
              >
                Request a password reset
              </Button>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Credentials" title="Change password" icon={KeyRound} description="Changing your password revokes every active session and refresh token, including this one." />
          <form onSubmit={changePassword} className="space-y-4 p-5" noValidate>
            {pwdError && (
              <Alert tone="danger" title="Password was not changed">
                {pwdError}
              </Alert>
            )}
            <Field label="Current password" htmlFor="current-password">
              <input id="current-password" type="password" autoComplete="current-password" className="input" required value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} />
            </Field>
            <Field label="New password" htmlFor="new-password" hint="At least 12 characters with uppercase and lowercase letters, a number and a symbol. It must differ from the current password.">
              <input id="new-password" type="password" autoComplete="new-password" className="input" required value={newPassword} onChange={(event) => setNewPassword(event.target.value)} />
            </Field>
            <Field label="Confirm new password" htmlFor="confirm-password" error={confirmPassword && confirmPassword !== newPassword ? 'New passwords do not match.' : null}>
              <input id="confirm-password" type="password" autoComplete="new-password" className="input" required value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} />
            </Field>
            <Button type="submit" icon={LockKeyhole} loading={pwdBusy} disabled={!currentPassword || !newPassword || !confirmPassword}>
              Change password &amp; sign out everywhere
            </Button>
          </form>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.25fr_0.75fr]">
        <Card>
          <CardHeader
            kicker="Private storage"
            title="Your uploaded media"
            icon={Database}
            description={`Media is private to your account.${retentionDays != null ? ` Automatic retention period: ${retentionDays} days.` : ''} Deleting media also removes derived analysis results, evidence and reports.`}
            actions={
              <Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => void loadMedia()} loading={mediaLoading}>
                Refresh
              </Button>
            }
          />
          <div className="p-5">
            {mediaError && (
              <Alert tone="danger" title="Media action failed" className="mb-4">
                {mediaError}
              </Alert>
            )}
            {mediaLoading && media.length === 0 ? (
              <LoadingPanel label="Loading your media…" />
            ) : media.length === 0 ? (
              <EmptyState icon={Database} title="No stored media" description="Uploaded audio and video files appear here until they expire or you delete them." />
            ) : (
              <div className="table-shell">
                <table className="data-table min-w-[720px]">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Pipeline</th>
                      <th>Size</th>
                      <th>Duration</th>
                      <th>Uploaded</th>
                      <th>Retention ends</th>
                      <th className="text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {media.map((item) => (
                      <tr key={item.id}>
                        <td className="max-w-[220px] truncate" title={item.original_filename}>
                          {item.original_filename}
                        </td>
                        <td>
                          <Badge value={item.media_type} tone={item.media_type === 'AUDIO' ? 'CYAN' : 'VIOLET'} />
                        </td>
                        <td className="font-mono text-xs">{formatBytes(item.size_bytes)}</td>
                        <td className="font-mono text-xs">{item.duration_seconds != null ? formatSeconds(item.duration_seconds, 1) : '—'}</td>
                        <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(item.created_at)}</td>
                        <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(item.expires_at)}</td>
                        <td className="text-right">
                          <Button
                            size="sm"
                            variant="danger"
                            icon={Trash2}
                            loading={deletingId === item.id}
                            disabled={deletingId !== null}
                            onClick={() => void deleteMedia(item)}
                            aria-label={`Delete ${item.original_filename}`}
                          >
                            Delete
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader kicker="Security posture" title="Built-in controls" icon={ShieldCheck} />
          <div className="p-5">
            <ul className="space-y-2.5 text-xs leading-relaxed text-slate-300">
              {[
                'Short-lived JWT access tokens held only in memory; rotating refresh tokens in an httpOnly, SameSite cookie.',
                'Argon2id password hashing and authentication rate limits.',
                'Role-based access control: ADMIN, ANALYST and VIEWER.',
                'Private file storage with short-lived signed URLs for media and evidence.',
                'Server-side file extension and binary signature validation before decoding.',
                'Consent-gated WebSocket streaming with token auth in the start message and in-memory-only processing.',
                'Append-only audit log with SHA-256 hash chaining for verification.',
                'Media retention expiry and user-initiated deletion of files and derived results.',
              ].map((item) => (
                <li key={item} className="flex items-start gap-2.5">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          kicker="Account activity"
          title="Your recent audit events"
          icon={Activity}
          description="Your own security-relevant events. The audit log is append-only and hash-chained."
          actions={
            <Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => void loadAudit()} loading={auditLoading}>
              Refresh
            </Button>
          }
        />
        <div className="p-5">
          {auditError && (
            <Alert tone="danger" title="Could not load account activity" className="mb-4">
              {auditError}
            </Alert>
          )}
          {auditLoading && audit.length === 0 ? (
            <LoadingPanel label="Loading account activity…" />
          ) : audit.length === 0 ? (
            <p className="text-xs text-slate-500">No audit events are recorded for your account yet.</p>
          ) : (
            <div className="table-shell">
              <table className="data-table min-w-[720px]">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Action</th>
                    <th>Resource</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.map((entry) => (
                    <tr key={entry.id}>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(entry.created_at)}</td>
                      <td className="whitespace-nowrap font-mono text-[11px] text-cyan-200">{entry.action}</td>
                      <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                        {entry.resource_type ? `${entry.resource_type}${entry.resource_id ? ` #${entry.resource_id}` : ''}` : '—'}
                      </td>
                      <td className="max-w-[360px] truncate font-mono text-[10px] text-slate-500" title={JSON.stringify(entry.details)}>
                        {JSON.stringify(entry.details)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>

      {user?.role === 'ADMIN' && (
        <div className="space-y-5">
          <Card>
            <CardHeader
              kicker="Administration"
              title="User roles"
              icon={Users}
              description="Changing a role revokes that user's active sessions immediately. You cannot remove your own administrator role."
              actions={
                <Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => void loadAdmin()}>
                  Refresh
                </Button>
              }
            />
            <div className="space-y-4 p-5">
              {adminError && (
                <Alert tone="danger" title="Administration action failed">
                  {adminError}
                </Alert>
              )}
              <div className="table-shell">
                <table className="data-table min-w-[760px]">
                  <thead>
                    <tr>
                      <th>User</th>
                      <th>Email</th>
                      <th>Current role</th>
                      <th>Created</th>
                      <th>New role</th>
                      <th className="text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {adminUsers.map((target) => (
                      <tr key={target.id}>
                        <td>{target.full_name || '—'} {target.id === user.id && <span className="ml-1 font-mono text-[10px] text-cyan-300">(you)</span>}</td>
                        <td className="text-xs text-slate-400">{target.email}</td>
                        <td>
                          <Badge value={target.role} />
                        </td>
                        <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(target.created_at)}</td>
                        <td>
                          <select
                            aria-label={`Role for ${target.email}`}
                            className="select py-1.5 text-xs"
                            value={roleDrafts[target.id] ?? target.role}
                            onChange={(event) => setRoleDrafts((prev) => ({ ...prev, [target.id]: event.target.value }))}
                          >
                            <option value="ADMIN">ADMIN</option>
                            <option value="ANALYST">ANALYST</option>
                            <option value="VIEWER">VIEWER</option>
                          </select>
                        </td>
                        <td className="text-right">
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={adminBusy === target.id}
                            disabled={(roleDrafts[target.id] ?? target.role) === target.role}
                            onClick={() => void saveRole(target)}
                          >
                            Save role
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader
              kicker="Tamper evidence"
              title="Audit hash chain"
              icon={ShieldCheck}
              description="Recomputes the hash chain from the first entry to the newest. Any modified or removed audit row breaks the chain."
              actions={
                <Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => void verifyChain()} loading={chainBusy}>
                  Verify chain
                </Button>
              }
            />
            <div className="p-5">
              {chain ? (
                <Alert
                  tone={chain.valid ? 'success' : 'danger'}
                  title={chain.valid ? `Audit chain intact · ${chain.entries} entries verified` : `Audit chain integrity failure at entry #${chain.first_invalid_id ?? 'unknown'}`}
                >
                  {chain.valid
                    ? 'Every audit entry matches its stored hash and the previous entry hash.'
                    : 'The stored audit history does not match its hash chain. Investigate database access immediately.'}
                </Alert>
              ) : (
                <p className="flex items-center gap-2 text-xs text-slate-500">
                  <XCircle className="h-3.5 w-3.5" aria-hidden /> Chain status is not loaded yet. Use Verify chain.
                </p>
              )}
            </div>
          </Card>
        </div>
      )}
      </>
      )}
    </div>
  );
}
