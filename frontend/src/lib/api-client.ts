import type { TokenOut } from "@/lib/types";

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "/api/v1").replace(/\/$/, "");

/** Normalised API error: `detail` is always a human-readable string; `body` keeps the raw payload. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly body: unknown;

  constructor(status: number, detail: string, body?: unknown) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.body = body;
  }

  /** Raw `detail` field (may be an object, e.g. 409 conflicts `{message, version}`). */
  get rawDetail(): unknown {
    return this.body && typeof this.body === "object" ? (this.body as Record<string, unknown>).detail : undefined;
  }
}

export function detailToMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return typeof body === "string" && body ? body : fallback;
  const b = body as Record<string, unknown>;
  const detail = b.detail;
  if (Array.isArray(b.errors) && b.errors.length) {
    const msgs = (b.errors as { loc?: unknown[]; msg?: string }[]).map((e) => {
      const loc = Array.isArray(e.loc) ? e.loc.filter((x) => x !== "body").join(".") : "";
      return loc ? `${loc}: ${e.msg}` : e.msg;
    });
    return `${typeof detail === "string" ? detail : "Validation error"}: ${msgs.join("; ")}`;
  }
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => (typeof d === "object" && d && "msg" in d ? String((d as { msg: unknown }).msg) : String(d))).join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof Error) return err.message;
  return "Something went wrong";
}

export interface TokenStore {
  getAccessToken(): string | null;
  getRefreshToken(): string | null;
  setTokens(t: TokenOut): void;
  clear(): void;
}

export interface ApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  tokens: TokenStore;
  /** Called once refreshing fails (session expired / revoked). */
  onAuthFailure?: () => void;
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Skip auth header and refresh logic (login/register/refresh). */
  anonymous?: boolean;
}

const NO_REFRESH_PATHS = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"];
const AUTH_STORAGE_KEY = "hsai-auth";

function readPersistedRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { state?: { refreshToken?: unknown } };
    const token = parsed?.state?.refreshToken;
    return typeof token === "string" && token ? token : null;
  } catch {
    return null;
  }
}

export function createApiClient(opts: ApiClientOptions) {
  const baseUrl = (opts.baseUrl ?? API_BASE_URL).replace(/\/$/, "");
  const doFetch: typeof fetch = (...args) => (opts.fetchImpl ?? globalThis.fetch)(...args);
  /** Single-flight: refresh tokens rotate, so concurrent 401s must share one refresh request. */
  let refreshPromise: Promise<string | null> | null = null;

  function buildUrl(path: string, query?: Query): string {
    const url = `${baseUrl}${path.startsWith("/") ? path : `/${path}`}`;
    if (!query) return url;
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null) qs.set(k, String(v));
    const s = qs.toString();
    return s ? `${url}?${s}` : url;
  }

  async function performRefresh(): Promise<string | null> {
    const primary = opts.tokens.getRefreshToken();
    const persisted = readPersistedRefreshToken();
    const candidates = Array.from(new Set([primary, persisted].filter((t): t is string => !!t)));
    if (!candidates.length) return null;
    for (let i = 0; i < candidates.length; i += 1) {
      const refreshToken = candidates[i];
      let res: Response;
      try {
        res = await doFetch(buildUrl("/auth/refresh"), {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      } catch {
        return null;
      }
      if (!res.ok) {
        const isAuthError = res.status === 401 || res.status === 403;
        if (isAuthError && i < candidates.length - 1) continue;
        // Only a definitive auth failure ends the session; transient errors keep the refresh token.
        if (isAuthError) {
          opts.tokens.clear();
          opts.onAuthFailure?.();
        }
        return null;
      }
      const t = (await res.json()) as TokenOut;
      opts.tokens.setTokens(t);
      return t.access_token;
    }
    return null;
  }

  function refresh(): Promise<string | null> {
    if (!refreshPromise) {
      refreshPromise = performRefresh().finally(() => {
        refreshPromise = null;
      });
    }
    return refreshPromise;
  }

  /** Low-level request returning the Response (used for blobs and SSE streams). Throws ApiError if !ok. */
  async function raw(method: string, path: string, ro: RequestOptions = {}): Promise<Response> {
    const isForm = typeof FormData !== "undefined" && ro.body instanceof FormData;
    const send = async (token: string | null) => {
      const headers: Record<string, string> = { Accept: "application/json", ...(ro.headers ?? {}) };
      if (ro.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
      if (token && !ro.anonymous) headers.Authorization = `Bearer ${token}`;
      return doFetch(buildUrl(path, ro.query), {
        method,
        headers,
        body: ro.body === undefined ? undefined : isForm ? (ro.body as FormData) : JSON.stringify(ro.body),
        signal: ro.signal,
      });
    };

    let token = ro.anonymous ? null : opts.tokens.getAccessToken();
    if (!ro.anonymous && !token && opts.tokens.getRefreshToken()) token = await refresh();
    let res = await send(token);

    if (res.status === 401 && !ro.anonymous && !NO_REFRESH_PATHS.some((p) => path.startsWith(p))) {
      const current = opts.tokens.getAccessToken();
      // Another request may already have refreshed while this one was in flight.
      const next = current && current !== token ? current : await refresh();
      if (next) res = await send(next);
    }

    if (!res.ok) {
      let body: unknown = undefined;
      const text = await res.text().catch(() => "");
      try {
        body = text ? JSON.parse(text) : undefined;
      } catch {
        body = text;
      }
      throw new ApiError(res.status, detailToMessage(body, res.statusText || `HTTP ${res.status}`), body);
    }
    return res;
  }

  async function request<T>(method: string, path: string, ro: RequestOptions = {}): Promise<T> {
    const res = await raw(method, path, ro);
    if (res.status === 204) return undefined as T;
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) return (await res.json()) as T;
    return (await res.text()) as unknown as T;
  }

  return {
    baseUrl,
    buildUrl,
    refresh,
    raw,
    request,
    get: <T>(path: string, ro?: RequestOptions) => request<T>("GET", path, ro),
    post: <T>(path: string, body?: unknown, ro?: RequestOptions) => request<T>("POST", path, { ...ro, body }),
    patch: <T>(path: string, body?: unknown, ro?: RequestOptions) => request<T>("PATCH", path, { ...ro, body }),
    put: <T>(path: string, body?: unknown, ro?: RequestOptions) => request<T>("PUT", path, { ...ro, body }),
    del: <T = void>(path: string, ro?: RequestOptions) => request<T>("DELETE", path, ro),
    /** Download a binary with auth and return it with the server-provided filename. */
    async blob(path: string, ro?: RequestOptions): Promise<{ blob: Blob; filename: string | null }> {
      const res = await raw("GET", path, ro);
      const cd = res.headers.get("content-disposition") || "";
      const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
      return { blob: await res.blob(), filename: m ? decodeURIComponent(m[1]) : null };
    },
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
