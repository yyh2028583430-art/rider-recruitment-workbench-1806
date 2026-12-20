// 所有请求统一走相对路径 /api/v1（生产由 Nginx 反代到 backend:8000；开发由 Vite proxy 转发）
const TOKEN_KEY = 'recruit1806_token';

export const AUTH_EVENT = 'recruit1806:unauthorized';

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export function getToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // 忽略存储不可用的情况（如隐私模式）
  }
}

type QueryValue = string | number | boolean | null | undefined;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  query?: Record<string, QueryValue>;
  /** 登录接口使用：不附带旧 token，也不触发全局 401 事件 */
  skipAuth?: boolean;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query, skipAuth = false } = options;

  let url = `/api/v1${path}`;
  if (query) {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        params.append(key, String(value));
      }
    });
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }

  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const token = getToken();
  if (token && !skipAuth) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: 'no-store',
    });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '网络异常，无法连接服务，请稍后重试');
  }

  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!res.ok) {
    const errObj = (data && typeof data === 'object' ? data : {}) as {
      code?: string;
      message?: string;
      detail?: unknown;
    };
    const code = errObj.code || (res.status === 401 ? 'UNAUTHORIZED' : `HTTP_${res.status}`);
    let message = errObj.message || `请求失败（HTTP ${res.status}）`;
    if (!errObj.message && Array.isArray(errObj.detail)) {
      message = errObj.detail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item) {
            return String((item as { msg?: unknown }).msg ?? '');
          }
          return typeof item === 'string' ? item : JSON.stringify(item);
        })
        .filter(Boolean)
        .join('；');
    }
    if (res.status === 401 && !skipAuth) {
      window.dispatchEvent(new CustomEvent(AUTH_EVENT));
    }
    throw new ApiError(res.status, code, message);
  }

  return data as T;
}

export function errorMessage(error: unknown, fallback = '操作失败，请稍后重试'): string {
  if (error instanceof ApiError) return error.message || fallback;
  if (error instanceof Error) return error.message || fallback;
  return fallback;
}
