import { useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowRight, KeyRound, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api, errorMessage } from '../services/api';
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
    <div className="auth-screen flex min-h-screen items-center justify-center bg-ink-950 px-4 py-8">
      <div className="auth-card w-full max-w-[380px]">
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

interface CodeProfile {
  code: string;
  full_name: string;
  role: string;
}

function cleanCode(value: string): string {
  return value.replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, 4);
}

/** Mirrors validate_password_strength in the backend. */
function weakPassword(value: string): boolean {
  return value.length < 12 || !/[a-z]/.test(value) || !/[A-Z]/.test(value) || !/[0-9]/.test(value);
}

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state as { from?: { pathname?: string }; notice?: string } | null) || null;
  const [step, setStep] = useState<'code' | 'password'>('code');
  const [code, setCode] = useState('');
  const [profile, setProfile] = useState<CodeProfile | null>(null);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={state?.from?.pathname || '/'} replace />;

  const submitCode = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const next = cleanCode(code);
    if (next.length !== 4) {
      setError('The secret code has exactly 4 characters.');
      return;
    }
    setBusy(true);
    try {
      const result = await api.post<CodeProfile>('/auth/code-check', { code: next }, false);
      setCode(next);
      setProfile(result);
      setPassword('');
      setStep('password');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const submitPassword = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(code, password);
      navigate(state?.from?.pathname || '/', { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const backToCode = () => {
    setStep('code');
    setPassword('');
    setError(null);
  };

  return (
    <AuthShell
      heading="Sign in"
      subheading="Use your secret code and password."
      footer={
        <>
          No account yet?{' '}
          <Link to="/register" className="font-medium text-cyan-300 transition-colors duration-150 hover:text-cyan-200">
            Create one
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
        <Alert tone="danger" className="mb-3" title={step === 'code' ? 'Code not accepted' : 'Sign-in failed'}>
          {error}
        </Alert>
      )}

      {step === 'code' ? (
        <form key="code" onSubmit={submitCode} className="auth-step space-y-3" noValidate>
          <div className="kicker">Step 1 of 2</div>
          <Field
            label="Secret code"
            htmlFor="login-code"
            hint="4 letters or numbers. Each code belongs to one person."
          >
            <input
              id="login-code"
              type="text"
              inputMode="text"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              maxLength={4}
              autoFocus
              required
              className="input text-center font-mono text-lg uppercase tracking-[0.5em]"
              placeholder="••••"
              value={code}
              onChange={(event) => setCode(cleanCode(event.target.value))}
            />
          </Field>
          <Button type="submit" loading={busy} icon={ArrowRight} className="w-full" disabled={cleanCode(code).length !== 4}>
            {busy ? 'Checking code…' : 'Continue'}
          </Button>
        </form>
      ) : (
        <form key="password" onSubmit={submitPassword} className="auth-step space-y-3" noValidate>
          <div className="kicker">Step 2 of 2</div>
          <div className="flex items-center gap-2 rounded-sm border border-slate-800 bg-ink-950 px-2.5 py-2">
            <KeyRound className="h-4 w-4 shrink-0 text-cyan-300" aria-hidden />
            <div className="min-w-0">
              <p className="truncate text-[13px] font-medium text-slate-100">{profile?.full_name || 'Account'}</p>
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-500">Code {code}</p>
            </div>
          </div>
          <Field label="Password" htmlFor="login-password">
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              autoFocus
              required
              className="input"
              placeholder="Password for this code"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
          <Button type="submit" loading={busy} icon={ArrowRight} className="w-full" disabled={!password}>
            {busy ? 'Signing in…' : 'Sign in'}
          </Button>
          <Button type="button" variant="ghost" icon={ArrowLeft} className="w-full" onClick={backToCode} disabled={busy}>
            Use a different code
          </Button>
        </form>
      )}
    </AuthShell>
  );
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (cleanCode(code).length !== 4) {
      setError('Choose a secret code with exactly 4 letters or numbers.');
      return;
    }
    if (weakPassword(password)) {
      setError('Use at least 12 characters with upper case, lower case and a digit.');
      return;
    }
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const outcome = await register(fullName.trim(), cleanCode(code), password);
      if (outcome.verificationRequired) {
        navigate('/', { replace: true });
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
      heading="Create an account"
      subheading="Pick a secret code and a password. No email is needed."
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className="font-medium text-cyan-300 transition-colors duration-150 hover:text-cyan-200">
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
      <form onSubmit={submit} className="auth-step space-y-3" noValidate>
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
        <Field
          label="Secret code"
          htmlFor="register-code"
          hint="4 letters or numbers. One code belongs to one person and cannot be reused."
        >
          <input
            id="register-code"
            type="text"
            inputMode="text"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={4}
            required
            className="input text-center font-mono text-lg uppercase tracking-[0.5em]"
            placeholder="••••"
            value={code}
            onChange={(event) => setCode(cleanCode(event.target.value))}
          />
        </Field>
        <Field label="Password" htmlFor="register-password" hint="At least 12 characters with upper case, lower case and a digit.">
          <input
            id="register-password"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            className="input"
            placeholder="At least 12 characters"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </Field>
        <Field
          label="Confirm password"
          htmlFor="register-confirm"
          error={confirm && confirm !== password ? 'Passwords do not match.' : null}
        >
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
        <Button
          type="submit"
          loading={busy}
          icon={ShieldCheck}
          className="w-full"
          disabled={!fullName || cleanCode(code).length !== 4 || password.length <= 6 || !confirm}
        >
          {busy ? 'Creating account…' : 'Create account'}
        </Button>
      </form>
    </AuthShell>
  );
}
