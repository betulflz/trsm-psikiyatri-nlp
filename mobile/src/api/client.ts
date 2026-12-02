import { ApiError, kindForStatus } from './errors';

export type ApiClient = {
  get<T>(path: string): Promise<T>;
  getText(path: string): Promise<string>;
  post<T>(path: string, body: unknown): Promise<T>;
  put<T>(path: string, body: unknown): Promise<T>;
  upload<T>(path: string, body: FormData): Promise<T>;
};

type Options = {
  getBaseUrl: () => string;
  getToken: () => string | null;
  onUnauthorized: () => void;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
};

const LOGIN_PATH = '/api/m/giris';
/** Bu uç noktaların 401'i oturumun bittiği anlamına gelmez (yanlış/süresi dolmuş giriş kodu); oturum kapatılmaz. */
const NO_LOGOUT_PATHS = [LOGIN_PATH, '/api/m/google/degistir'];

export function createApiClient({
  getBaseUrl,
  getToken,
  onUnauthorized,
  fetchImpl = fetch,
  timeoutMs = 10_000,
}: Options): ApiClient {
  async function request<T>(method: 'GET' | 'POST' | 'PUT', path: string, body?: unknown, upload = false): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), upload ? 65_000 : timeoutMs);
    const token = getToken();
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body !== undefined && !upload) headers['Content-Type'] = 'application/json';
    let response: Response;
    try {
      response = await fetchImpl(getBaseUrl().replace(/\/+$/, '') + path, {
        method,
        headers,
        body: upload ? body as FormData : body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (error) {
      // İstek ağa çıkmadan da düşebilir (ör. dosya okunamadı); gerçek nedeni Expo terminalinde göster.
      if (__DEV__) console.warn(`İstek başarısız: ${method} ${path}`, error);
      throw new ApiError('ag', null, 'Sunucuya ulaşılamıyor.');
    } finally {
      clearTimeout(timer);
    }
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    if (response.ok) return payload as T;
    const data = (payload ?? {}) as { hata?: string; kod?: string; hasta_id?: unknown };
    const hastaId = typeof data.hasta_id === 'number' && Number.isSafeInteger(data.hasta_id) && data.hasta_id > 0 ? data.hasta_id : undefined;
    const error = new ApiError(kindForStatus(response.status), response.status, data.hata ?? '', data.kod, hastaId, payload as Record<string, unknown>);
    if (error.kind === 'yetkisiz' && !NO_LOGOUT_PATHS.includes(path)) onUnauthorized();
    throw error;
  }

  async function getText(path: string): Promise<string> {
    const token = getToken(); const headers: Record<string, string> = { Accept: 'text/plain' };
    if (token) headers.Authorization = `Bearer ${token}`;
    let response: Response;
    try { response = await fetchImpl(getBaseUrl().replace(/\/+$/, '') + path, { headers }); }
    catch { throw new ApiError('ag', null, 'Sunucuya ulaşılamıyor.'); }
    if (response.ok) return response.text();
    let payload: any = {}; try { payload = await response.json(); } catch { /* boş hata gövdesi */ }
    const error = new ApiError(kindForStatus(response.status), response.status, payload.hata ?? '', payload.kod, undefined, payload);
    if (error.kind === 'yetkisiz' && !NO_LOGOUT_PATHS.includes(path)) onUnauthorized();
    throw error;
  }

  return {
    get: (path) => request('GET', path),
    getText,
    post: (path, body) => request('POST', path, body),
    put: (path, body) => request('PUT', path, body),
    upload: (path, body) => request('POST', path, body, true),
  };
}
