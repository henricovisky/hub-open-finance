/**
 * @file AuthProvider.tsx
 * @description Provedor de autenticação e permissões: gerencia sessão do usuário, token JWT, bloqueio por inatividade e listener de expiração.
 */
import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from 'react';
import { api, setAccessToken } from '@/lib/api/client';
import { CurrentUser, PermissionsContext, computePermissions } from '@/lib/permissions';

/** Contrato exposto pelo contexto de autenticação para os componentes consumidores. */
interface AuthContextType {
  user: CurrentUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  isLocked: boolean;
  unlock: () => void;
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  isLoading: true,
  isAuthenticated: false,
  login: async () => {},
  logout: async () => {},
  isLocked: false,
  unlock: () => {},
});

/** Tempo limite de inatividade antes de bloquear a interface (15 minutos). */
const INACTIVITY_TIMEOUT_MS = 15 * 60 * 1000;

/**
 * Provedor raiz de autenticação e controle de acesso (RBAC).
 * Mantém o usuário autenticado sincronizado com /auth/me e injeta o PermissionsContext derivado.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLocked, setIsLocked] = useState(false);
  const lastActivityRef = useRef<number>(Date.now());
  // Evita chamada duplicada a /auth/me durante dupla montagem em React StrictMode
  const didBootstrapRef = useRef<boolean>(false);

  // Consulta os dados do usuário autenticado na inicialização ou após login sem payload de usuário
  const fetchCurrentUser = useCallback(async () => {
    try {
      const res = await api.get<{ status: string; data: CurrentUser }>('/auth/me');
      const userData = res.data || res;
      setUser(userData);
      return userData;
    } catch {
      setUser(null);
      return null;
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Carrega a sessão ao montar e reage ao evento global de token expirado (HTTP 401)
  useEffect(() => {
    if (!didBootstrapRef.current) {
      didBootstrapRef.current = true;
      fetchCurrentUser();
    }

    const handleExpired = () => {
      setUser(null);
      setAccessToken(null);
    };

    window.addEventListener('auth:expired', handleExpired);
    return () => window.removeEventListener('auth:expired', handleExpired);
  }, [fetchCurrentUser]);

  // Detector de inatividade para bloqueio automático da tela após 15 minutos sem interação
  useEffect(() => {
    if (!user) return;

    const handleActivity = () => {
      lastActivityRef.current = Date.now();
    };

    const interval = setInterval(() => {
      if (Date.now() - lastActivityRef.current > INACTIVITY_TIMEOUT_MS) {
        setIsLocked(true);
      }
    }, 60 * 1000);

    window.addEventListener('mousemove', handleActivity);
    window.addEventListener('keydown', handleActivity);
    window.addEventListener('touchstart', handleActivity);

    return () => {
      clearInterval(interval);
      window.removeEventListener('mousemove', handleActivity);
      window.removeEventListener('keydown', handleActivity);
      window.removeEventListener('touchstart', handleActivity);
    };
  }, [user]);

  /** Autentica o usuário com e-mail e senha, armazenando o token e atualizando o estado da sessão. */
  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const res = await api.post<any>('/auth/login', { email, password });
      const token = res.access_token || res.data?.access_token;
      if (token) {
        setAccessToken(token);
      }
      if (res.user) {
        setUser(res.user);
      } else {
        await fetchCurrentUser();
      }
      setIsLocked(false);
    } finally {
      setIsLoading(false);
    }
  };

  /** Encerra a sessão no servidor e limpa token, usuário e estado de bloqueio localmente. */
  const logout = async () => {
    try {
      await api.post('/auth/logout');
    } catch {
      // Ignora erro de rede no logout para garantir limpeza local da sessão
    } finally {
      setUser(null);
      setAccessToken(null);
      setIsLocked(false);
    }
  };

  /** Desbloqueia a tela após inatividade e reinicia o marcador temporal de atividade. */
  const unlock = () => {
    lastActivityRef.current = Date.now();
    setIsLocked(false);
  };

  // Calcula permissões RBAC com base no papel (ADMIN/MEMBER) do usuário atual
  const permissions = computePermissions(user);

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: !!user,
        login,
        logout,
        isLocked,
        unlock,
      }}
    >
      <PermissionsContext.Provider value={permissions}>
        {children}
      </PermissionsContext.Provider>
    </AuthContext.Provider>
  );
}

/** Hook utilitário para acessar o estado e as ações do AuthContext. */
export function useAuth() {
  return useContext(AuthContext);
}
