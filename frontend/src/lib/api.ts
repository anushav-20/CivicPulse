const BASE = import.meta.env.VITE_API_URL ?? "";
const TOKEN_KEY = "civicpulse.token";

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: string[]) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 401 && token) {
    // Expired or revoked session: fall back to public access.
    tokenStore.clear();
    window.dispatchEvent(new Event("civicpulse:logout"));
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = body.detail;
    if (typeof d === "string") throw new ApiError(res.status, d);
    if (d?.message) throw new ApiError(res.status, d.message, d.errors);
    if (Array.isArray(d)) throw new ApiError(res.status, d.map((x: { msg: string }) => x.msg).join("; "));
    throw new ApiError(res.status, `Request failed (${res.status})`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

/** Download a server-generated report, sending the auth header so tier rules apply. */
export async function download(path: string, filename: string) {
  const token = tokenStore.get();
  const res = await fetch(`${BASE}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  URL.revokeObjectURL(url);
}

export type Role = "public" | "researcher" | "analyst" | "admin";
export interface Metric { metric: string; category: string; unit: string; tier: "public" | "advanced"; min_year: number; max_year: number }
export interface Stat { metric: string; category: string; value: number; unit: string; tier: string; year: number }
export interface BillRow { id: number; state: string; number: string; title: string; category: string; status: string; session_year: number; introduced_on: string; sponsors: string | null }

export const label = (s: string) => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const fmt = (v: number | null | undefined) =>
  v == null ? "—" : Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : v.toLocaleString(undefined, { maximumFractionDigits: 1 });
