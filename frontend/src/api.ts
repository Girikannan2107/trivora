const BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const TOKEN_KEY = "trivora.token";

export type User = {
  id: string;
  username: string;
  full_name: string;
  email: string;
  role: "admin" | "analyst" | "learner";
  role_label: string;
  workspace: "admin" | "workspace";
  last_login?: string;
  created_at?: string;
  active: boolean;
  prefs: Record<string, unknown>;
};

export class ApiError extends Error {
  status: number;
  runId?: string;
  constructor(status: number, message: string, runId?: string) {
    super(message);
    this.status = status;
    this.runId = runId;
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY) || "",
  set: (t: string, remember: boolean) => {
    (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, t);
  },
  clear: () => {
    localStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(TOKEN_KEY);
  },
};

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = {};
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
  });
  if (res.status === 401 && path !== "/api/auth/login") {
    onUnauthorized();
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    let runId: string | undefined;
    try {
      const j = await res.json();
      const d = j.detail;
      if (typeof d === "string") msg = d;
      else if (d && typeof d === "object" && "message" in d) {
        msg = d.message;
        runId = d.run_id;
      } else if (Array.isArray(d)) msg = d.map((x: { msg: string; loc?: string[] }) => `${x.loc?.slice(-1)[0] ?? ""}: ${x.msg}`).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg, runId);
  }
  return res.json() as Promise<T>;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
export const api = {
  get: <T = any>(path: string) => request<T>("GET", path),
  post: <T = any>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T = any>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T = any>(path: string, body: unknown) => request<T>("PATCH", path, body),
  form: <T = any>(path: string, form: FormData) => request<T>("POST", path, form, true),
  async download(path: string, filename: string) {
    const res = await fetch(`${BASE}${path}`, { headers: { Authorization: `Bearer ${token.get()}` } });
    if (!res.ok) throw new ApiError(res.status, "Download failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  },
};
