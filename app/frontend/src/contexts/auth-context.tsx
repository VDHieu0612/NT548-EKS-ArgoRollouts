import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api, AUTH_STORAGE_KEY } from '@/lib/api';

export type AuthUser = {
  id: string;
  name: string;
  username?: string;
  email: string;
};

type AuthContextValue = {
  user: AuthUser | null;
  ready: boolean;
  login: (user: AuthUser, accessToken: string) => void;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const restoreSession = async () => {
      const stored = localStorage.getItem(AUTH_STORAGE_KEY);
      if (!stored) {
        setReady(true);
        return;
      }

      try {
        const parsed = JSON.parse(stored);
        if (!parsed?.accessToken) {
          localStorage.removeItem(AUTH_STORAGE_KEY);
          setReady(true);
          return;
        }
        const response = await api.get('/api/auth/me');
        setUser(response.data.user);
      } catch {
        localStorage.removeItem(AUTH_STORAGE_KEY);
        setUser(null);
      } finally {
        setReady(true);
      }
    };

    restoreSession();
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      ready,
      login: (nextUser, accessToken) => {
        localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ accessToken, user: nextUser }));
        setUser(nextUser);
      },
      logout: () => {
        localStorage.removeItem(AUTH_STORAGE_KEY);
        setUser(null);
        api.post('/api/auth/signout').catch(() => undefined);
      },
    }),
    [user, ready]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return context;
}
