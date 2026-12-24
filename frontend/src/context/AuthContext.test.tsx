import { useState } from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from './AuthContext';
import { SESSION_HINT_KEY, setSessionHint } from '../services/api';

function Probe() {
  const { user, loading } = useAuth();
  if (loading) return <p>loading</p>;
  return <p>{user ? `signed-in:${user.email}` : 'anonymous'}</p>;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const USER = { id: 1, email: 'analyst@example.com', full_name: 'Analyst', role: 'ANALYST', email_verified: true, created_at: '2026-01-01T00:00:00Z' };

function RegisterProbe() {
  const { register, user, loading } = useAuth();
  const [message, setMessage] = useState('');
  if (loading) return <p>loading</p>;
  return (
    <div>
      <p>{user ? `signed-in:${user.email}` : 'anonymous'}</p>
      <button
        type="button"
        onClick={async () => {
          const outcome = await register('New User', 'new@example.com', 'TestPassword#2026');
          setMessage(outcome.verificationRequired ? `pending:${outcome.delivery?.status}` : 'signed-in');
        }}
      >
        register
      </button>
      <p>{message}</p>
    </div>
  );
}

describe('AuthProvider session restore', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it('shows the login page on a first visit without calling the refresh endpoint', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    expect(fetchMock).not.toHaveBeenCalled();
    expect(localStorage.getItem(SESSION_HINT_KEY)).toBeNull();
  });

  it('restores a valid session when a session hint exists', async () => {
    setSessionHint(true);
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ access_token: 'token-1', user: USER }));
    vi.stubGlobal('fetch', fetchMock);
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText('signed-in:analyst@example.com')).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/auth/refresh');
    expect(localStorage.getItem(SESSION_HINT_KEY)).toBe('1');
  });

  it('clears the hint and stays anonymous when the refresh token is rejected', async () => {
    setSessionHint(true);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Invalid refresh token' }, 401)));
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    expect(localStorage.getItem(SESSION_HINT_KEY)).toBeNull();
  });

  it('keeps a new registration signed out when email verification is required', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        user: { ...USER, email: 'new@example.com', email_verified: false },
        verification_required: true,
        email_verified: false,
        email_delivery: { status: 'NOT_DELIVERED', provider: 'development', delivered: false, recipient_masked: 'n*w@example.com', attempts: 1 },
        message: 'Account created.',
      }, 201),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(
      <AuthProvider>
        <RegisterProbe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'register' }));
    await waitFor(() => expect(screen.getByText('pending:NOT_DELIVERED')).toBeInTheDocument());
    // No session hint is stored because no session was issued.
    expect(localStorage.getItem(SESSION_HINT_KEY)).toBeNull();
    expect(screen.getByText('anonymous')).toBeInTheDocument();
  });

  it('treats a 204 refresh as a normal signed-out state', async () => {
    setSessionHint(true);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    expect(localStorage.getItem(SESSION_HINT_KEY)).toBeNull();
  });
});
