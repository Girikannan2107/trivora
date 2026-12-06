/* The session lives in an HttpOnly cookie set by the API, so no token is ever stored in the
   browser's JavaScript-readable storage. */
import { changed } from "./store";

const BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export type Role = "admin" | "manager" | "mentor" | "founder";
export type User = {
  id: string; username: string; full_name: string; email: string; role: Role; role_label: string;
  startups: string[]; title: string; last_login?: string; created_at?: string; active: boolean;
  prefs: Record<string, unknown>;
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  let res: Response;
  // On a first start the server answers 503 with Retry-After while it loads the SAMPLE data
  // (before any handler runs, so repeating the request is safe). Wait and retry for up to ~2 minutes.
  for (let attempt = 0; ; attempt++) {
    res = await fetch(`${BASE}${path}`, {
      method, headers, credentials: BASE ? "include" : "same-origin",
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    });
    const retry = Number(res.headers.get("Retry-After"));
    if (res.status !== 503 || !retry || attempt >= 30) break;
    await sleep(Math.min(Math.max(retry, 1), 10) * 1000);
  }
  if (res.status === 401 && !path.startsWith("/api/auth/")) onUnauthorized();
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const j = await res.json();
      const d = j.detail;
      if (typeof d === "string") msg = d;
      else if (Array.isArray(d)) msg = d.map((x: { msg: string; loc?: string[] }) => `${x.loc?.slice(-1)[0] ?? ""}: ${x.msg}`).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  // every successful change tells all pages (and other tabs) to refresh what they show
  if (method !== "GET" && !path.startsWith("/api/auth/") && !NO_SYNC.some((p) => path.startsWith(p))) changed();
  return res.json() as Promise<T>;
}

// read-like POSTs that change nothing others display
const NO_SYNC = ["/api/radar", "/api/discover/check", "/api/assist", "/api/admin/mlflow/test"];

// While a page computes its cache key, GETs record their URL instead of fetching.
let capturing: string[] | null = null;
export function captureGets(fn: () => unknown): string[] {
  capturing = [];
  try { const p = fn() as Promise<unknown> | undefined; p?.catch?.(() => {}); } catch { /* ignore */ }
  const urls = capturing;
  capturing = null;
  return urls;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
export const api = {
  get: <T = any>(path: string): Promise<T> => {
    if (capturing) { capturing.push(path); return new Promise<T>(() => {}); }
    return request<T>("GET", path);
  },
  post: <T = any>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T = any>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T = any>(path: string, body: unknown) => request<T>("PATCH", path, body),
  del: <T = any>(path: string) => request<T>("DELETE", path),
  form: <T = any>(path: string, form: FormData) => request<T>("POST", path, form, true),
  async download(path: string, filename: string) {
    const res = await fetch(`${BASE}${path}`, { credentials: BASE ? "include" : "same-origin" });
    if (!res.ok) throw new ApiError(res.status, "Download failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  },
};

/** A large upload is processed over several requests: the server answers with `progress` until it is done. */
export type UploadProgress = { phase: "extract" | "embed" | "index"; done: number; total: number } | null;

export function progressLabel(p: UploadProgress): string {
  if (!p) return "";
  if (p.phase === "index") return `Building the index for ${p.total} chunks…`;
  return `${p.phase === "extract" ? "Reading" : "Embedding"} ${p.done} of ${p.total} chunks…`;
}

/** Keep asking the server to continue a paused upload until the document is Ready (or fails). */
export async function untilProcessed<T extends { id: string; progress?: UploadProgress }>(
  doc: T, onProgress?: (p: UploadProgress) => void): Promise<T> {
  let d = doc;
  while (d.progress) {
    onProgress?.(d.progress);
    d = await api.post<T>(`/api/documents/${d.id}/continue`);
  }
  onProgress?.(null);
  return d;
}
