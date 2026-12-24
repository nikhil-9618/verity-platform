import { useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, MailCheck, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ApiError, api, errorMessage } from '../services/api';
import { Alert, Button, Field } from '../components/ui';

export function AuthShell({
  children,
  heading,
  subheading,
  footer,
}: {
  children: ReactNode;
  heading: string;
  subheading: string;
  footer: ReactNode;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink-950 px-4 py-8">
      <div className="w-full max-w-[360px]">
        <div className="mb-4 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-cyan-300" aria-hidden />
          <span className="text-[13px] font-semibold text-white">Deepfake Detection</span>
        </div>
        <div className="panel p-5">
          <h1 className="text-lg font-semibold text-white">{heading}</h1>
          <p className="mt-0.5 text-xs text-slate-400">{subheading}</p>
          <div className="mt-4">{children}</div>
        </div>
        <div className="mt-3 text-center text-xs text-slate-400">{footer}</div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state as { from?: { pathname?: string }; notice?: string; email?: string } | null) || null;
  const [email, setEmail] = useState(state?.email ?? '');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [resendNotice, setResendNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resendBusy, setResendBusy] = useState(false);

  if (user) return <Navigate to={state?.from?.pathname || '/'} replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNeedsVerification(false);
    setResendNotice(null);
    setBusy(true);
    try {
      await login(email.trim(), password);
      navigate(state?.from?.pathname || '/', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 403 && /verif/i.test(err.message)) {
        setNeedsVerification(true);
      }
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const resend = async () => {
    if (!email.trim()) return;
    setResendBusy(true);
    setResendNotice(null);
    try {
      const response = await api.post<{ message: string }>('/auth/resend-verification', { email: email.trim() }, false);
      setResendNotice(response.message);
    } catch (err) {
      setResendNotice(errorMessage(err));
    } finally {
      setResendBusy(false);
    }
  };

  return (
    <AuthShell
      heading="Sign in"
      subheading="Sign in to your workspace."
      footer={
        <>
          No account yet?{' '}
          <Link to="/register" className="font-medium text-cyan-300 hover:text-cyan-200">
            Create an account
          </Link>
        </>
      }
    >
      {state?.notice && (
        <Alert tone="success" className="mb-3">
          {state.notice}
        </Alert>
      )}
      {error && (
        <Alert tone="danger" className="mb-3" title="Sign-in failed">
          {error}
          {needsVerification && (
            <Button size="sm" variant="secondary" icon={MailCheck} className="mt-2" loading={resendBusy} onClick={() => void resend()}>
              Resend verification email
            </Button>
          )}
        </Alert>
      )}
      {resendNotice && (
        <Alert tone="info" className="mb-3" title="Verification email">
          {resendNotice}
        </Alert>
      )}
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Field label="Email address" htmlFor="login-email">
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            required
            className="input"
            placeholder="analyst@organization.example"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Field label="Password" htmlFor="login-password">
          <input
            id="login-password"
            type="password"
            autoComplete="current-password"
            required
            className="input"
            placeholder="Enter your password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </Field>
        <div className="flex justify-end">
          <Link to="/forgot-password" className="text-xs font-medium text-cyan-300 hover:text-cyan-200">
            Forgot password?
          </Link>
        </div>
        <Button type="submit" loading={busy} icon={ArrowRight} className="w-full" disabled={!email || !password}>
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </AuthShell>
  );
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const outcome = await register(fullName.trim(), email.trim(), password);
      if (outcome.verificationRequired) {
        navigate('/verify-email/pending', {
          replace: true,
          state: { email: outcome.user.email, message: outcome.message, delivery: outcome.delivery },
        });
        return;
      }
      navigate('/', { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      heading="Create account"
      subheading="New accounts start with the Analyst role. You must verify your email before you can sign in."
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className="font-medium text-cyan-300 hover:text-cyan-200">
            Sign in
          </Link>
        </>
      }
    >
      {error && (
        <Alert tone="danger" className="mb-3" title="Registration failed">
          {error}
        </Alert>
      )}
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Field label="Full name" htmlFor="register-name">
          <input
            id="register-name"
            type="text"
            autoComplete="name"
            required
            maxLength={120}
            className="input"
            placeholder="Alex Morgan"
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
          />
        </Field>
        <Field label="Email address" htmlFor="register-email">
          <input
            id="register-email"
            type="email"
            autoComplete="email"
            required
            className="input"
            placeholder="analyst@organization.example"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Field
          label="Password"
          htmlFor="register-password"
          hint="At least 12 characters, with uppercase and lowercase letters and a number."
        >
          <input
            id="register-password"
            type="password"
            autoComplete="new-password"
            required
            className="input"
            placeholder="Create a strong password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </Field>
        <Field label="Confirm password" htmlFor="register-confirm" error={confirm && confirm !== password ? 'Passwords do not match.' : null}>
          <input
            id="register-confirm"
            type="password"
            autoComplete="new-password"
            required
            className="input"
            placeholder="Repeat your password"
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
          />
        </Field>
        <Button type="submit" loading={busy} icon={ShieldCheck} className="w-full" disabled={!fullName || !email || !password || !confirm}>
          {busy ? 'Creating account…' : 'Create account'}
        </Button>
      </form>
    </AuthShell>
  );
}
