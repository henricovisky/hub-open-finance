/**
 * @file client.ts
 * @description Cliente HTTP central da API (/api/v1) baseado em Fetch, com gerenciamento de token Bearer, cookies de sessão e interceptação de erro 401.
 */

// Cache em memória do token de acesso JWT para evitar leituras repetidas do localStorage
let accessToken: string | null = null;

/**
 * Define ou limpa o token de acesso JWT em memória e no localStorage.
 */
export function setAccessToken(token: string | null) {
  accessToken = token;
  if (token) {
    try {
      localStorage.setItem('hub_access_token', token);
    } catch {
      // Ignora erro de localStorage em contextos restritos
    }
  } else {
    try {
      localStorage.removeItem('hub_access_token');
    } catch {
      // Ignora erro de localStorage em contextos restritos
    }
  }
}

/**
 * Recupera o token JWT atual da memória ou do localStorage caso exista.
 */
export function getAccessToken(): string | null {
  if (accessToken) return accessToken;
  try {
    const saved = localStorage.getItem('hub_access_token');
    if (saved) {
      accessToken = saved;
      return saved;
    }
  } catch {
    // Ignora falha de leitura no storage
  }
  return null;
}

const API_BASE_URL = '/api/v1';

/**
 * Executa uma requisição HTTP autenticada contra o backend FastAPI,
 * serializando query params, injetando Bearer token e disparando 'auth:expired' em respostas 401.
 */
async function request<T>(method: string, path: string, data?: any, params?: Record<string, any>): Promise<T> {
  let url = `${API_BASE_URL}/${path.replace(/^\//, '')}`;

  // Monta query string ignorando valores nulos, indefinidos ou vazios
  if (params && Object.keys(params).length > 0) {
    const searchParams = new URLSearchParams();
    for (const [key, val] of Object.entries(params)) {
      if (val !== undefined && val !== null && val !== '') {
        searchParams.append(key, String(val));
      }
    }
    const queryString = searchParams.toString();
    if (queryString) {
      url += (url.includes('?') ? '&' : '?') + queryString;
    }
  }

  const token = getAccessToken();
  const headers: Record<string, string> = {
    'Accept': 'application/json',
  };

  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const options: RequestInit = {
    method,
    headers,
    credentials: 'include', // Envia cookies HttpOnly quando presentes
  };

  if (data !== undefined && (method === 'POST' || method === 'PATCH' || method === 'PUT')) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data);
  }

  const response = await fetch(url, options);

  // Intercepta HTTP 401 extraindo a mensagem do backend e evita derrubar sessão no fluxo de login/verificação
  if (response.status === 401) {
    let errorDetail = 'Não autorizado (401)';
    try {
      const errJson = await response.json();
      errorDetail = errJson.detail || errJson.message || errorDetail;
    } catch {
      // Mantém mensagem padrão quando o corpo não for JSON
    }
    const cleanPath = path.replace(/^\//, '');
    const isAuthAttempt = cleanPath === 'auth/login' || cleanPath === 'auth/verify-password';
    if (!isAuthAttempt) {
      setAccessToken(null);
      window.dispatchEvent(new CustomEvent('auth:expired'));
    }
    throw new Error(errorDetail);
  }

  // Extrai mensagem detalhada de erro retornada pelo backend quando disponível
  if (!response.ok) {
    let errorDetail = `Erro HTTP ${response.status}`;
    try {
      const errJson = await response.json();
      errorDetail = errJson.detail || errJson.message || errorDetail;
    } catch {
      // Falha ao parsear JSON de erro; mantém mensagem com código HTTP
    }
    throw new Error(errorDetail);
  }

  if (response.status === 204) {
    return {} as T;
  }

  return response.json();
}

/** Fachada tipada com métodos HTTP padrão para consumo pelos hooks e páginas. */
export const api = {
  get: <T = any>(path: string, params?: Record<string, any>) => request<T>('GET', path, undefined, params),
  post: <T = any>(path: string, data?: any, params?: Record<string, any>) => request<T>('POST', path, data, params),
  patch: <T = any>(path: string, data?: any, params?: Record<string, any>) => request<T>('PATCH', path, data, params),
  put: <T = any>(path: string, data?: any, params?: Record<string, any>) => request<T>('PUT', path, data, params),
  delete: <T = any>(path: string, params?: Record<string, any>) => request<T>('DELETE', path, undefined, params),
};
