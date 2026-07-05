import { API, type ApiService } from "@/lib/config";
import { ApiError, NetworkError, type ApiErrorBody } from "./errors";
import { tokenStore, type TokenPair } from "./tokenStore";

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  /** JSON body; serialized automatically. */
  body?: unknown;
  /** Query params. Arrays produce repeated keys (?k=a&k=b). Nullish values are skipped. */
  query?: Record<string, string | number | boolean | Array<string | number> | null | undefined>;
  /** Send the Authorization header (default true). The platform API opts out. */
  auth?: boolean;
  signal?: AbortSignal;
}

/** Raw shape returned by /auth/login and /auth/refresh. */
interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

/** Callback invoked when refresh fails and the session must be dropped. */
type SessionExpiredHandler = () => void;
let onSessionExpired: SessionExpiredHandler | null = null;
export function setSessionExpiredHandler(handler: SessionExpiredHandler | null): void {
  onSessionExpired = handler;
}

function buildUrl(service: ApiService, path: string, query?: RequestOptions["query"]): string {
  const base = API[service];
  const u = new URL(`${base}${path.startsWith("/") ? path : `/${path}`}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value == null) continue;
      if (Array.isArray(value)) {
        for (const item of value) u.searchParams.append(key, String(item));
      } else {
        u.searchParams.set(key, String(value));
      }
    }
  }
  return u.toString();
}

async function parseError(response: Response): Promise<ApiError> {
  let body: ApiErrorBody | null = null;
  let message = `Request failed (${response.status})`;
  try {
    const data = (await response.json()) as ApiErrorBody | { detail?: unknown };
    body = data as ApiErrorBody;
    if (typeof data.detail === "string") {
      message = data.detail;
    } else if (Array.isArray(data.detail)) {
      // FastAPI validation errors: [{ loc, msg, type }]
      message = data.detail
        .map((e: { msg?: string }) => e?.msg)
        .filter(Boolean)
        .join("; ") || message;
    }
  } catch {
    // non-JSON error body
  }
  return new ApiError(response.status, message, body?.error_type ?? "ApiError", body);
}

// Single-flight refresh: concurrent 401s share one refresh promise.
let refreshInFlight: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const refreshToken = tokenStore.getRefresh();
  if (!refreshToken) return null;
  try {
    const res = await fetch(buildUrl("identity", "/auth/refresh"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) return null;
    const data = (await res.json()) as TokenResponse;
    const pair: TokenPair = {
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
      expiresIn: data.expires_in,
    };
    tokenStore.save(pair);
    return pair.accessToken;
  } catch {
    return null;
  }
}

async function ensureRefreshed(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = refreshAccessToken().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function rawRequest(
  service: ApiService,
  path: string,
  options: RequestOptions,
  accessToken: string | null,
): Promise<Response> {
  const headers: Record<string, string> = {};
  const hasBody = options.body !== undefined;
  if (hasBody) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  try {
    return await fetch(buildUrl(service, path, options.query), {
      method: options.method ?? "GET",
      headers,
      body: hasBody ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new NetworkError();
  }
}

/**
 * Perform an authenticated JSON request against one of the backend services.
 *
 * On a 401 with a stored refresh token, the access token is refreshed once
 * (single-flight) and the request is retried. A failed refresh clears the
 * session and notifies the registered handler.
 */
export async function request<T>(service: ApiService, path: string, options: RequestOptions = {}): Promise<T> {
  const useAuth = options.auth !== false;
  const accessToken = useAuth ? tokenStore.getAccess() : null;

  let response = await rawRequest(service, path, options, accessToken);

  if (response.status === 401 && useAuth && tokenStore.getRefresh()) {
    const refreshed = await ensureRefreshed();
    if (refreshed) {
      response = await rawRequest(service, path, options, refreshed);
    } else {
      tokenStore.clear();
      onSessionExpired?.();
    }
  }

  if (!response.ok) {
    const error = await parseError(response);
    if (error.status === 401 && useAuth) {
      tokenStore.clear();
      onSessionExpired?.();
    }
    throw error;
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

/** Convenience verbs. */
export const api = {
  get: <T>(service: ApiService, path: string, opts?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(service, path, { ...opts, method: "GET" }),
  post: <T>(service: ApiService, path: string, body?: unknown, opts?: Omit<RequestOptions, "method">) =>
    request<T>(service, path, { ...opts, method: "POST", body }),
  patch: <T>(service: ApiService, path: string, body?: unknown, opts?: Omit<RequestOptions, "method">) =>
    request<T>(service, path, { ...opts, method: "PATCH", body }),
  del: <T>(service: ApiService, path: string, opts?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(service, path, { ...opts, method: "DELETE" }),
};
