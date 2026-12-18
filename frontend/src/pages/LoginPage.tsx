import { useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, BadgeCheck, FileSearch, LockKeyhole, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { errorMessage } from '../services/api';
import { Alert, Button, Field } from '../components/ui';

export function AuthShell({
  children,
  heading,
  subheading,
  footer,
}: {
  children: React.ReactNode;
  heading: string;
  subheading: string;
  footer: React.ReactNode;
}) {
  return (
    <div className="relative min-h-screen overflow-hidden">
      <div className="pointer-events-none absolute inset-0 bg-grid [background-size:44px_44px] opacity-60" aria-hidden />
      <div className="pointer-events-none absolute -right-40 -top-40 h-[520px] w-[520px] rounded-full bg-cyan-500/10 blur-3xl" aria-hidden />
      <div className="relative mx-auto grid min-h-screen max-w-[1280px] items-center gap-10 px-5 py-10 lg:grid-cols-[1.05fr_0.95fr] lg:px-10">
        <section className="hidden lg:block">
          <div className="mb-8 inline-flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-cyan-400/40 bg-gradient-to-br from-cyan-400/25 to-teal-400/5 text-cyan-300 shadow-glow">
              <ShieldCheck className="h-6 w-6" aria-hidden />
            </div>
            <div>
              <p className="text-lg font-semibold tracking-[0.2em] text-white">SENTINEL</p>
              <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-500">AI media forensics &amp; verification</p>
            </div>
          </div>
          <p className="kicker mb-4">Forensic decision support</p>
          <h2 className="max-w-xl text-4xl font-semibold leading-[1.15] tracking-tight text-white">
            Separate the media from the message. Verify both.
          </h2>
          <p className="mt-5 max-w-lg text-sm leading-relaxed text-slate-400">
            An investigation console for independent audio and video manipulation analysis, identity verification through
            trusted channels, and explainable communication security assessment.
          </p>
          <ul className="mt-9 space-y-4">
            {[
              {
                icon: FileSearch,
                title: 'Independent media pipelines',
                text: 'Audio and video are analyzed by separate models and thresholds. Findings are never merged into one score.',
              },
              {
                icon: BadgeCheck,
                title: 'Verification beyond the media',
                text: 'Trusted callbacks, challenge-response and registered identities. Face presence or voice similarity never proves identity.',
              },
              {
                icon: LockKeyhole,
                title: 'Private by design',
                text: 'Private file storage with short-lived signed links, role-based access, consent-gated live analysis and a tamper-evident audit chain.',
              },
            ].map((item) => (
              <li key={item.title} className="flex items-start gap-3.5">
                <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-800 bg-ink-850 text-cyan-300">
                  <item.icon className="h-4 w-4" aria-hidden />
                </div>
                <div>
                  <p className="text-sm font-medium text-slate-100">{item.title}</p>
                  <p className="mt-0.5 max-w-md text-xs leading-relaxed text-slate-500">{item.text}</p>
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-10 max-w-lg rounded-xl border border-amber-500/25 bg-amber-500/[0.05] px-4 py-3 text-xs leading-relaxed text-amber-100/85">
            <span className="font-semibold text-amber-200">Research prototype.</span> Bundled models are development
            calibrations (one pretrained ASVspoof 2019 checkpoint; one single-identity video model). Treat outputs as
            review evidence, not proof.
          </div>
        </section>

        <section className="mx-auto w-full max-w-md">
          <div className="mb-6 flex items-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-400/40 bg-cyan-400/10 text-cyan-300">
              <ShieldCheck className="h-5 w-5" aria-hidden />
            </div>
            <div>
              <p className="text-base font-semibold tracking-[0.18em] text-white">SENTINEL</p>
              <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-slate-500">Forensic console</p>
            </div>
          </div>
          <div className="panel p-6 md:p-8">
            <div className="kicker mb-2">Secure access</div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">{heading}</h1>
            <p className="mt-1.5 text-sm text-slate-400">{subheading}</p>
            <div className="mt-6">{children}</div>
          </div>
          <div className="mt-5 text-center text-sm text-slate-400">{footer}</div>
        </section>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state as { from?: { pathname?: string }; notice?: string } | null) || null;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={state?.from?.pathname || '/'} replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(email.trim(), password);
      navigate(state?.from?.pathname || '/', { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      heading="Sign in"
      subheading="Access your private investigation workspace."
      footer={
        <>
          No account yet?{' '}
          <Link to="/register" className="font-medium text-cyan-300 hover:text-cyan-200">
            Create an analyst account
          </Link>
        </>
      }
    >
      {state?.notice && (
        <Alert tone="success" className="mb-4">
          {state.notice}
        </Alert>
      )}
      {error && (
        <Alert tone="danger" className="mb-4" title="Sign-in failed">
          {error}
        </Alert>
      )}
      <form onSubmit={submit} className="space-y-4" noValidate>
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
        <Button type="submit" loading={busy} icon={ArrowRight} className="w-full" disabled={!email || !password}>
          {busy ? 'Signing in…' : 'Sign in securely'}
        </Button>
      </form>
      <p className="mt-5 text-center text-[11px] leading-relaxed text-slate-500">
        Sessions use short-lived access tokens and rotating refresh cookies. Rate limits protect sign-in attempts.
      </p>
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
      await register(fullName.trim(), email.trim(), password);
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
      subheading="New accounts start with the Analyst role. An administrator can change roles later."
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
        <Alert tone="danger" className="mb-4" title="Registration failed">
          {error}
        </Alert>
      )}
      <form onSubmit={submit} className="space-y-4" noValidate>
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
          hint="At least 12 characters, with uppercase and lowercase letters, a number and a symbol."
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
          {busy ? 'Creating account…' : 'Create secure account'}
        </Button>
      </form>
      <p className="mt-5 text-[11px] leading-relaxed text-slate-500">
        Passwords are hashed with Argon2id. Uploaded media is private to your account and removed after the retention period.
      </p>
    </AuthShell>
  );
}
