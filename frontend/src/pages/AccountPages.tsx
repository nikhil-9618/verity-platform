import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { ArrowRight, CheckCircle2, KeyRound, MailCheck, ShieldCheck } from 'lucide-react';
import { AuthShell } from './LoginPage';
import { Alert, Button, Field, Spinner } from '../components/ui';
import { api, errorMessage } from '../services/api';
import type { EmailDeliveryStatus } from '../types';

type VerifyState = 'idle' | 'checking' | 'success' | 'error';

export function VerifyPendingPage() {
  const location = useLocation();
  const state = (location.state as { email?: string; message?: string; delivery?: EmailDeliveryStatus | null } | null) || null;
  const [email, setEmail] = useState(state?.email ?? '');
  const [notice, setNotice] = useState<string | null>(state?.message ?? null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const resend = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const response = await api.post<{ message: string }>('/auth/resend-verification', { email: email.trim() }, false);
      setNotice(response.message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      heading="Verify your email"
      subheading="Your account is locked until the address is verified. This proves you own the mailbox."
      footer={
        <>
          Already verified?{' '}
          <Link to="/login" className="font-medium text-cyan-300 hover:text-cyan-200">
            Sign in
          </Link>
        </>
      }
    >
      {state?.delivery && state.delivery.delivered === false && (
        <Alert tone="warning" className="mb-3" title="The email was not delivered">
          The mail provider did not accept the message ({state.delivery.status.replace(/_/g, ' ').toLowerCase()}). No email
          was sent. Use the resend button below, or contact the administrator.
        </Alert>
      )}
      {notice && (
        <Alert tone="info" className="mb-3" title={state?.delivery?.delivered === false ? 'Verification email status' : 'Check your inbox'}>
          {notice}
        </Alert>
      )}
      {error && (
        <Alert tone="danger" className="mb-3" title="Resend failed">
          {error}
        </Alert>
      )}
      <form onSubmit={resend} className="space-y-3" noValidate>
        <Field label="Email address" htmlFor="pending-email">
          <input
            id="pending-email"
            type="email"
            autoComplete="email"
            required
            className="input"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Button type="submit" loading={busy} icon={MailCheck} className="w-full" disabled={!email}>
          Resend verification email
        </Button>
      </form>
      <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
        The link expires after 24 hours and works one time. If the address already belongs to a verified account, no new
        email is sent.
      </p>
    </AuthShell>
  );
}

export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';
  const [state, setState] = useState<VerifyState>(token ? 'checking' : 'idle');
  const [message, setMessage] = useState<string | null>(null);
  const location = useLocation();

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    api
      .post<{ message: string }>('/auth/verify-email', { token }, false)
      .then((response) => {
        if (cancelled) return;
        setMessage(response.message);
        setState('success');
      })
      .catch((err) => {
        if (cancelled) return;
        setMessage(errorMessage(err));
        setState('error');
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (!token) {
    // No token in the URL: show the pending screen with the email form.
    return <VerifyPendingPage />;
  }

  return (
    <AuthShell
      heading="Verify your email"
      subheading="We check the link from your email and mark the address as verified."
      footer={
        <>
          Need a new link?{' '}
          <Link
            to="/verify-email/pending"
            state={{ email: (location.state as { email?: string } | null)?.email }}
            className="font-medium text-cyan-300 hover:text-cyan-200"
          >
            Resend verification email
          </Link>
        </>
      }
    >
      {state === 'checking' && (
        <div className="flex items-center gap-2 text-sm text-slate-300">
          <Spinner className="h-4 w-4" /> Checking the link…
        </div>
      )}
      {state === 'success' && (
        <>
          <Alert tone="success" title="Email verified">
            {message}
          </Alert>
          <Link to="/login" className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-cyan-300 hover:text-cyan-200">
            Go to sign in <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </>
      )}
      {state === 'error' && (
        <>
          <Alert tone="danger" title="This link did not work">
            {message}
          </Alert>
          <p className="mt-3 text-xs leading-relaxed text-slate-400">
            Verification links expire and work one time. Request a new one from the sign-in page or the link below.
          </p>
        </>
      )}
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const response = await api.post<{ message: string }>('/auth/forgot-password', { email: email.trim() }, false);
      setNotice(response.message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      heading="Forgot password"
      subheading="We send a one-time reset link if the address belongs to an account."
      footer={
        <>
          Remembered it?{' '}
          <Link to="/login" className="font-medium text-cyan-300 hover:text-cyan-200">
            Back to sign in
          </Link>
        </>
      }
    >
      {notice && (
        <Alert tone="success" className="mb-3" title="Check your inbox">
          {notice}
        </Alert>
      )}
      {error && (
        <Alert tone="danger" className="mb-3" title="Request failed">
          {error}
        </Alert>
      )}
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Field label="Email address" htmlFor="forgot-email">
          <input
            id="forgot-email"
            type="email"
            autoComplete="email"
            required
            className="input"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Button type="submit" loading={busy} icon={KeyRound} className="w-full" disabled={!email}>
          Send reset link
        </Button>
      </form>
      <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
        The answer is the same whether or not an account exists. This prevents email address discovery.
      </p>
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = useCallback(
    async (event: FormEvent) => {
      event.preventDefault();
      setError(null);
      if (password !== confirm) {
        setError('Passwords do not match.');
        return;
      }
      setBusy(true);
      try {
        await api.post<{ message: string }>('/auth/reset-password', { token, new_password: password }, false);
        setDone(true);
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setBusy(false);
      }
    },
    [password, confirm, token],
  );

  return (
    <AuthShell
      heading="Choose a new password"
      subheading="All previous sessions are signed out when the password changes."
      footer={
        <>
          Back to{' '}
          <Link to="/login" className="font-medium text-cyan-300 hover:text-cyan-200">
            sign in
          </Link>
        </>
      }
    >
      {!token && (
        <Alert tone="danger" title="Reset link is missing">
          Open the link from your email again, or request a new one.
        </Alert>
      )}
      {done && (
        <>
          <Alert tone="success" title="Password changed">
            Sign in with your new password.
          </Alert>
          <Link to="/login" className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-cyan-300 hover:text-cyan-200">
            Go to sign in <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </>
      )}
      {!done && token && (
        <>
          {error && (
            <Alert tone="danger" className="mb-3" title="Password was not changed">
              {error}
            </Alert>
          )}
          <form onSubmit={submit} className="space-y-3" noValidate>
            <Field
              label="New password"
              htmlFor="reset-password"
              hint="At least 12 characters, with uppercase and lowercase letters and a number."
            >
              <input
                id="reset-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={12}
                className="input"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </Field>
            <Field
              label="Confirm new password"
              htmlFor="reset-confirm"
              error={confirm && confirm !== password ? 'Passwords do not match.' : null}
            >
              <input
                id="reset-confirm"
                type="password"
                autoComplete="new-password"
                required
                className="input"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
              />
            </Field>
            <Button type="submit" loading={busy} icon={ShieldCheck} className="w-full" disabled={!password || !confirm}>
              Set new password
            </Button>
          </form>
        </>
      )}
      {done && (
        <p className="mt-3 flex items-center gap-1.5 text-[11px] text-emerald-300">
          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> Reset tokens work one time and expire after 30 minutes.
        </p>
      )}
    </AuthShell>
  );
}
