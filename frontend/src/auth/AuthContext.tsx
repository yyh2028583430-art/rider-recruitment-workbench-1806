import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { AUTH_EVENT, api, getToken, setToken } from '../api/client';
import type { Employee, LoginResponse } from '../types';

interface AuthState {
  employee: Employee | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<Employee>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [employee, setEmployee] = useState<Employee | null>(null);
  const [loading, setLoading] = useState<boolean>(() => Boolean(getToken()));

  useEffect(() => {
    let cancelled = false;
    async function restore() {
      if (!getToken()) {
        setLoading(false);
        return;
      }
      try {
        const me = await api<Employee>('/auth/me');
        if (!cancelled) setEmployee(me);
      } catch {
        if (!cancelled) {
          setToken(null);
          setEmployee(null);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    restore();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const onUnauthorized = () => {
      setToken(null);
      setEmployee(null);
    };
    window.addEventListener(AUTH_EVENT, onUnauthorized);
    return () => window.removeEventListener(AUTH_EVENT, onUnauthorized);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api<LoginResponse>('/auth/login', {
      method: 'POST',
      body: { username, password },
      skipAuth: true,
    });
    setToken(res.access_token);
    setEmployee(res.employee);
    return res.employee;
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setEmployee(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({ employee, loading, login, logout }),
    [employee, loading, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
