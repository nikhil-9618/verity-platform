import { useCallback, useEffect, useState } from 'react';
import { Activity, Database, Mail, RefreshCw, ShieldCheck, UserCog, Users } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Field, LoadingPanel, PageHeader } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { api, errorMessage } from '../services/api';
import type { AuditEntry } from '../types';
import { formatBytes, formatDateTime, prettyLabel } from '../utils/format';

interface AdminUserRow {
  id: number;
  email: string;
  login_code: string | null;
  full_name: string | null;
  role: 'ADMIN' | 'ANALYST' | 'VIEWER';
  is_active: boolean;
  email_verified: boolean;
  email_verified_at: string | null;
  created_at: string;
}

interface ChainResult {
  valid: boolean;
  entries: number;
  first_invalid_id: number | null;
}

interface StorageStatus {
  backend: string;
  durable: boolean;
  used_bytes: number | null;
  limit_bytes: number;
  used_percent: number | null;
  objects: number | null;
}

interface AdminStatus {
  database: { dialect: string; persistent: boolean; url_scheme: string };
  storage?: StorageStatus;
  environment: string;
  email: { provider: string; configured: boolean; produces_real_delivery: boolean };
  email_verification_required: boolean;
  bootstrap_admin_configured: boolean;
  frontend_base_url: string;
}

function deleteTitle(row: AdminUserRow, currentUserId: number | undefined): string {
  if (row.id === currentUserId) return 'You cannot delete your own account';
  if (row.role === 'ADMIN') return 'The role must change first: change it, then delete the account';
  return 'Delete this account and its data';
}

export function AdminPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [counts, setCounts] = useState<{ total: number; unverified: number; inactive: number } | null>(null);
  const [query, setQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [busyUser, setBusyUser] = useState<number | null>(null);
  const [roleDrafts, setRoleDrafts] = useState<Record<number, string>>({});

  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditActions, setAuditActions] = useState<string[]>([]);
  const [actionPrefix, setActionPrefix] = useState('');
  const [actorFilter, setActorFilter] = useState('');
  const [since, setSince] = useState('');
  const [auditLoading, setAuditLoading] = useState(true);
  const [auditError, setAuditError] = useState<string | null>(null);

  const [chain, setChain] = useState<ChainResult | null>(null);
  const [chainBusy, setChainBusy] = useState(false);
  const [status, setStatus] = useState<AdminStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(false);

  const loadUsers = useCallback(async () => {
    if (!isAdmin) return;
    setUsersLoading(true);
    setUsersError(null);
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set('q', query.trim());
      if (roleFilter) params.set('role', roleFilter);
      const response = await api.get<{
        items: AdminUserRow[];
        counts: { total: number; unverified: number; inactive: number };
      }>(`/admin/users?${params.toString()}`);
      setUsers(response.items);
      setCounts(response.counts);
      setRoleDrafts(Object.fromEntries(response.items.map((item) => [item.id, item.role])));
    } catch (err) {
      setUsersError(errorMessage(err));
    } finally {
      setUsersLoading(false);
    }
  }, [isAdmin, query, roleFilter]);

  const loadAudit = useCallback(async () => {
    if (!isAdmin) return;
    setAuditLoading(true);
    setAuditError(null);
    try {
      const params = new URLSearchParams({ limit: '100' });
      if (actionPrefix.trim()) params.set('action_prefix', actionPrefix.trim());
      if (actorFilter.trim()) params.set('actor_user_id', actorFilter.trim());
      if (since) params.set('since', since);
      const response = await api.get<{ items: AuditEntry[]; total: number; actions: string[] }>(
        `/admin/audit?${params.toString()}`,
      );
      setAudit(response.items);
      setAuditTotal(response.total);
      setAuditActions(response.actions);
    } catch (err) {
      setAuditError(errorMessage(err));
    } finally {
      setAuditLoading(false);
    }
  }, [isAdmin, actionPrefix, actorFilter, since]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  useEffect(() => {
    void loadAudit();
  }, [loadAudit]);

  const loadStatus = useCallback(async () => {
    if (!isAdmin) return;
    setStatusLoading(true);
    try {
      setStatus(await api.get<AdminStatus>('/admin/status'));
    } catch {
      setStatus(null);
    } finally {
      setStatusLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  if (!isAdmin) {
    return (
      <div className="space-y-4">
        <PageHeader kicker="Administration" title="Administrators only" />
        <Alert tone="warning" title="Access denied">
          This section is available to the ADMIN role only. The API checks the role for every request, so hiding the
          page is not the control.
        </Alert>
      </div>
    );
  }

  const saveRole = async (target: AdminUserRow) => {
    const nextRole = roleDrafts[target.id];
    if (!nextRole || nextRole === target.role) return;
    setBusyUser(target.id);
    setUsersError(null);
    try {
      await api.patch(`/admin/users/${target.id}/role`, { role: nextRole });
      await loadUsers();
      await loadAudit();
    } catch (err) {
      setUsersError(errorMessage(err));
    } finally {
      setBusyUser(null);
    }
  };

  const toggleActive = async (target: AdminUserRow) => {
    if (target.id === user?.id) return;
    if (target.is_active && !window.confirm(`Deactivate ${target.email}? All sessions are revoked immediately.`)) return;
    setBusyUser(target.id);
    setUsersError(null);
    try {
      await api.patch(`/admin/users/${target.id}/active`, { is_active: !target.is_active });
      await loadUsers();
      await loadAudit();
    } catch (err) {
      setUsersError(errorMessage(err));
    } finally {
      setBusyUser(null);
    }
  };

  const deleteUser = async (target: AdminUserRow) => {
    if (target.id === user?.id || target.role === 'ADMIN') return;
    const label = target.login_code ? `secret code ${target.login_code}` : `account #${target.id}`;
    const ok = window.confirm(
      `Delete ${label}? This erases the account, its media, analyses and reports. It cannot be undone.`,
    );
    if (!ok) return;
    setBusyUser(target.id);
    setUsersError(null);
    try {
      await api.delete(`/admin/users/${target.id}`);
      await loadUsers();
      await loadAudit();
    } catch (err) {
      setUsersError(errorMessage(err));
    } finally {
      setBusyUser(null);
    }
  };

  const revokeSessions = async (target: AdminUserRow) => {
    if (!window.confirm(`Revoke every session for ${target.email}?`)) return;
    setBusyUser(target.id);
    setUsersError(null);
    try {
      await api.post(`/admin/users/${target.id}/revoke-sessions`, {});
      await loadAudit();
    } catch (err) {
      setUsersError(errorMessage(err));
    } finally {
      setBusyUser(null);
    }
  };

  const verifyChain = async () => {
    setChainBusy(true);
    try {
      setChain(await api.get<ChainResult>('/admin/audit/verify'));
    } catch (err) {
      setAuditError(errorMessage(err));
    } finally {
      setChainBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        kicker="Administration"
        title="Users and audit"
        description="Privileged actions are recorded in the append-only audit log. Private media stays owner-only, including for administrators."
      />

      {status && (
        <Card>
          <CardHeader kicker="Deployment" title="Security posture" icon={ShieldCheck} description="Live settings reported by the API. No secrets are returned." />
          <div className="grid gap-3 p-5 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-sm border border-slate-800 bg-ink-950/40 p-3">
              <p className="kicker flex items-center gap-1.5"><Database className="h-3 w-3" aria-hidden /> Database</p>
              <p className="mt-1 text-slate-200">{status.database.dialect}</p>
              <p className={status.database.persistent ? 'text-emerald-300' : 'text-amber-300'}>
                {status.database.persistent ? 'Persistent storage' : 'Not persistent'}
              </p>
            </div>
            <div className="rounded-sm border border-slate-800 bg-ink-950/40 p-3">
              <p className="kicker flex items-center gap-1.5"><Mail className="h-3 w-3" aria-hidden /> Email</p>
              <p className="mt-1 text-slate-200">{status.email.provider}</p>
              <p className={status.email.produces_real_delivery ? 'text-emerald-300' : 'text-amber-300'}>
                {status.email.produces_real_delivery ? 'Real delivery' : 'No real delivery'}
              </p>
            </div>
            <div className="rounded-sm border border-slate-800 bg-ink-950/40 p-3">
              <p className="kicker">Email verification</p>
              <p className="mt-1 text-slate-200">{status.email_verification_required ? 'Required' : 'Disabled'}</p>
              <p className="text-slate-500">Environment: {status.environment}</p>
            </div>
            <div className="rounded-sm border border-slate-800 bg-ink-950/40 p-3">
              <p className="kicker">Bootstrap admin</p>
              <p className="mt-1 text-slate-200">{status.bootstrap_admin_configured ? 'Configured' : 'Not configured'}</p>
              <p className="text-slate-500">Created once at startup</p>
            </div>
          </div>
        </Card>
      )}

      {status?.storage && (
        <Card>
          <CardHeader
            kicker="Storage"
            title="Durable storage"
            icon={Database}
            description="How much of the free database the saved media and evidence copies use."
            actions={
              <Button size="sm" variant="secondary" icon={RefreshCw} loading={statusLoading} onClick={() => void loadStatus()}>
                Refresh
              </Button>
            }
          />
          <div className="space-y-3 p-5">
            {status.storage.used_bytes == null ? (
              <Alert tone="info" title="No durable copy in use">
                The backend is <span className="font-mono">{status.storage.backend}</span>. Media and evidence live on the
                host disk only, so nothing counts against the free database.
              </Alert>
            ) : (
              <>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-lg text-slate-100">
                    {formatBytes(status.storage.used_bytes)}{' '}
                    <span className="text-xs text-slate-400">of {formatBytes(status.storage.limit_bytes)} used</span>
                  </p>
                  <p className="text-xs text-slate-400">
                    {status.storage.used_percent == null ? '—' : `${status.storage.used_percent}%`}
                    {status.storage.objects != null && ` · ${status.storage.objects} stored objects`}
                  </p>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full rounded-full ${
                      (status.storage.used_percent ?? 0) >= 90
                        ? 'bg-rose-500'
                        : (status.storage.used_percent ?? 0) >= 75
                          ? 'bg-amber-400'
                          : 'bg-emerald-400'
                    }`}
                    style={{ width: `${Math.min(status.storage.used_percent ?? 0, 100)}%` }}
                    role="progressbar"
                    aria-valuenow={status.storage.used_percent ?? 0}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-label="Durable storage used"
                  />
                </div>
                {(status.storage.used_percent ?? 0) >= 75 ? (
                  <Alert tone={(status.storage.used_percent ?? 0) >= 90 ? 'danger' : 'warning'} title="Delete old media">
                    Storage is at {status.storage.used_percent}%. When it reaches the limit, new uploads stop with error
                    507. Delete media you no longer need, or the retention cleanup removes expired media at the next
                    start.
                  </Alert>
                ) : (
                  <p className="text-[11px] text-slate-500">
                    New uploads stop with error 507 when the limit is reached. Retention cleanup removes expired media at
                    each API start.
                  </p>
                )}
              </>
            )}
          </div>
        </Card>
      )}

      <Card>
        <CardHeader
          kicker="Users"
          title={counts ? `${counts.total} accounts` : 'Accounts'}
          icon={Users}
          description={counts ? `${counts.unverified} unverified, ${counts.inactive} deactivated.` : undefined}
          actions={
            <Button size="sm" variant="secondary" icon={RefreshCw} loading={usersLoading} onClick={() => void loadUsers()}>
              Refresh
            </Button>
          }
        />
        <div className="space-y-4 p-5">
          {usersError && <Alert tone="danger" title="User action failed">{usersError}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Search" htmlFor="admin-search">
              <input
                id="admin-search"
                className="input"
                placeholder="Secret code or name"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') void loadUsers();
                }}
              />
            </Field>
            <Field label="Role" htmlFor="admin-role-filter">
              <select id="admin-role-filter" className="select" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}>
                <option value="">All roles</option>
                <option value="ADMIN">ADMIN</option>
                <option value="ANALYST">ANALYST</option>
                <option value="VIEWER">VIEWER</option>
              </select>
            </Field>
          </div>

          {usersLoading && users.length === 0 ? (
            <LoadingPanel label="Loading accounts…" />
          ) : users.length === 0 ? (
            <EmptyState icon={Users} title="No accounts match" description="Change the filters and try again." />
          ) : (
            <div className="table-shell">
              <table className="data-table min-w-[1060px]">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th>Secret code</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>New role</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((row) => (
                    <tr key={row.id}>
                      <td>
                        <span className="block max-w-[200px] truncate">{row.full_name || '—'}</span>
                        <span className="font-mono text-[10px] text-slate-500">#{row.id}</span>
                      </td>
                      <td><Badge value={row.role} /></td>
                      <td className="font-mono text-[13px] uppercase tracking-[0.24em] text-slate-200">
                        {row.login_code ?? '—'}
                      </td>
                      <td>
                        <Badge value={row.is_active ? 'ACTIVE' : 'DEACTIVATED'} tone={row.is_active ? 'VERIFIED' : 'FAILED'} />
                      </td>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(row.created_at)}</td>
                      <td>
                        <select
                          aria-label={`Role for ${row.login_code ?? row.email}`}
                          className="select py-1.5 text-xs"
                          value={roleDrafts[row.id] ?? row.role}
                          disabled={busyUser === row.id}
                          onChange={(event) => setRoleDrafts((prev) => ({ ...prev, [row.id]: event.target.value }))}
                        >
                          <option value="ADMIN">ADMIN</option>
                          <option value="ANALYST">ANALYST</option>
                          <option value="VIEWER">VIEWER</option>
                        </select>
                      </td>
                      <td className="text-right">
                        <div className="flex flex-wrap justify-end gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={busyUser === row.id}
                            disabled={(roleDrafts[row.id] ?? row.role) === row.role}
                            onClick={() => void saveRole(row)}
                          >
                            Save role
                          </Button>
                          <Button size="sm" variant="ghost" disabled={row.id === user?.id} onClick={() => void toggleActive(row)}>
                            {row.is_active ? 'Deactivate' : 'Reactivate'}
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => void revokeSessions(row)}>
                            Revoke sessions
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            disabled={row.id === user?.id || row.role === 'ADMIN' || busyUser === row.id}
                            title={deleteTitle(row, user?.id)}
                            onClick={() => void deleteUser(row)}
                          >
                            Delete
                          </Button>
                        </div>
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
        <CardHeader
          kicker="Audit"
          title={auditTotal ? `${auditTotal} events` : 'Audit events'}
          icon={Activity}
          description="Append-only and hash-chained. Filters run on the server."
          actions={
            <>
              <Button size="sm" variant="secondary" icon={RefreshCw} loading={auditLoading} onClick={() => void loadAudit()}>
                Refresh
              </Button>
              <Button size="sm" variant="secondary" icon={ShieldCheck} loading={chainBusy} onClick={() => void verifyChain()}>
                Verify chain
              </Button>
            </>
          }
        />
        <div className="space-y-4 p-5">
          {auditError && <Alert tone="danger" title="Audit action failed">{auditError}</Alert>}
          {chain && (
            <Alert
              tone={chain.valid ? 'success' : 'danger'}
              title={chain.valid ? `Audit chain intact · ${chain.entries} entries` : `Chain failure at entry #${chain.first_invalid_id ?? 'unknown'}`}
            >
              {chain.valid
                ? 'Every entry matches its stored hash and the previous entry hash.'
                : 'The stored history does not match its hash chain. Investigate database access immediately.'}
            </Alert>
          )}
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Action prefix" htmlFor="audit-prefix" hint="For example auth. or admin.">
              <input id="audit-prefix" className="input font-mono text-xs" value={actionPrefix} onChange={(event) => setActionPrefix(event.target.value)} placeholder="auth." />
            </Field>
            <Field label="Actor user id" htmlFor="audit-actor">
              <input id="audit-actor" className="input font-mono text-xs" inputMode="numeric" value={actorFilter} onChange={(event) => setActorFilter(event.target.value.replace(/[^0-9]/g, ''))} placeholder="Any" />
            </Field>
            <Field label="Since" htmlFor="audit-since" hint={`${auditActions.length} distinct actions recorded`}>
              <input id="audit-since" type="date" className="input" value={since} onChange={(event) => setSince(event.target.value)} />
            </Field>
          </div>

          {auditLoading && audit.length === 0 ? (
            <LoadingPanel label="Loading audit events…" />
          ) : audit.length === 0 ? (
            <EmptyState icon={Activity} title="No events match" description="Clear the filters to see recent events." />
          ) : (
            <div className="table-shell">
              <table className="data-table min-w-[860px]">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Actor</th>
                    <th>Action</th>
                    <th>Resource</th>
                    <th>Details</th>
                    <th>IP</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.map((entry) => (
                    <tr key={entry.id}>
                      <td className="whitespace-nowrap text-xs text-slate-400">{formatDateTime(entry.created_at)}</td>
                      <td className="font-mono text-[11px] text-slate-400">{entry.actor_user_id ?? '—'}</td>
                      <td className="whitespace-nowrap font-mono text-[11px] text-cyan-200">{entry.action}</td>
                      <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                        {entry.resource_type ? `${entry.resource_type}${entry.resource_id ? ` #${entry.resource_id}` : ''}` : '—'}
                      </td>
                      <td className="max-w-[320px] truncate font-mono text-[10px] text-slate-500" title={JSON.stringify(entry.details)}>
                        {JSON.stringify(entry.details)}
                      </td>
                      <td className="font-mono text-[10px] text-slate-500">{entry.ip_address ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
            <UserCog className="h-3 w-3" aria-hidden /> Role changes and session revocations are recorded. {prettyLabel('ADMIN')} accounts cannot read other users' media.
          </p>
        </div>
      </Card>
    </div>
  );
}
