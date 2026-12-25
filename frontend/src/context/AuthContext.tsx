import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, hasSessionHint, refreshSession, setAccessToken, setSessionHint } from '../services/api';
import type { AuthResponse, AuthUser, RegisterResponse } from '../types';

export interface RegisterOutcome {
  user: AuthUser;
  verificationRequired: boolean;
  delivery: RegisterResponse['email_delivery'] | null;
  message: string;
}

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (code: string, password: string) => Promise<AuthUser>;
  register: (fullName: string, code: string, password: string) => Promise<RegisterOutcome>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<AuthUser | null>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    // First visit: there is no session hint, so do not call /auth/refresh.
    // That avoids an expected 401 in the console for anonymous visitors.
    if (!hasSessionHint()) {
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    refreshSession()
      .then((sessionUser) => {
        if (!cancelled) setUser(sessionUser);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (code: string, password: string) => {
    const data = await api.post<AuthResponse>('/auth/code-login', { code: code.trim().toUpperCase(), password }, false);
    setAccessToken(data.access_token ?? null);
    setSessionHint(Boolean(data.access_token));
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(async (fullName: string, code: string, password: string): Promise<RegisterOutcome> => {
    const data = await api.post<RegisterResponse>(
      '/auth/code-register',
      { full_name: fullName, code: code.trim().toUpperCase(), password },
      false,
    );
    if (data.access_token) {
      // Email verification is disabled on this deployment.
      setAccessToken(data.access_token);
      setSessionHint(true);
      setUser(data.user);
    }
    return {
      user: data.user,
      verificationRequired: Boolean(data.verification_required),
      delivery: data.email_delivery ?? null,
      message: data.message,
    };
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.post('/auth/logout', {});
    } catch {
      // Local session is cleared even when the server cannot be reached.
    }
    setAccessToken(null);
    setSessionHint(false);
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const next = await refreshSession();
    setUser(next);
    return next;
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, refreshUser }),
    [user, loading, login, register, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
