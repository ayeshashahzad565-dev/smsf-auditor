import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

/** The browser talks to Next.js only; next.config.ts forwards /api/* to FastAPI. */
export const API_BASE = "/api";

const USER_KEY = "smsf-user";

export function getUser(): string {
  if (typeof window === "undefined") return "auditor";
  return window.localStorage.getItem(USER_KEY) || "auditor";
}

const userListeners = new Set<() => void>();

export function setUser(name: string) {
  window.localStorage.setItem(USER_KEY, name);
  userListeners.forEach((fn) => fn());
}

export function subscribeUser(fn: () => void) {
  userListeners.add(fn);
  return () => userListeners.delete(fn);
}

/** FastAPI error: `detail` is a string, a {message, problems} object or a validation list. */
export class ApiError extends Error {
  status: number;
  problems: string[];

  constructor(status: number, detail: unknown) {
    let message = `Request failed (${status})`;
    let problems: string[] = [];
    if (typeof detail === "string") {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = "Some fields are not valid.";
      problems = detail.map((d: { loc?: unknown[]; msg?: string }) =>
        `${(d.loc ?? []).filter((x) => x !== "body").join(" › ")}: ${d.msg ?? "invalid"}`);
    } else if (detail && typeof detail === "object") {
      const d = detail as { message?: string; problems?: string[] };
      message = d.message ?? message;
      problems = d.problems ?? [];
    }
    super(message);
    this.status = status;
    this.problems = problems;
  }
}

async function errorFrom(response: Response): Promise<ApiError> {
  const text = await response.text();
  try {
    const body = JSON.parse(text);
    return new ApiError(response.status, body?.detail ?? body);
  } catch {
    return new ApiError(response.status, text || response.statusText);
  }
}

const userHeader: Middleware = {
  onRequest({ request }) {
    request.headers.set("X-User", getUser());
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: API_BASE });
api.use(userHeader);

/** Unwrap an openapi-fetch result: return data or throw ApiError. */
export async function unwrap<T>(p: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await p;
  // openapi-fetch has already read and parsed the body into `error`.
  if (error !== undefined || !response.ok) {
    const body = error as { detail?: unknown } | string | undefined;
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : body;
    throw new ApiError(response.status, detail || response.statusText);
  }
  return data as T;
}

/** For endpoints without a declared response model (typed in ./types.ts). */
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-User", getUser());
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) throw await errorFrom(response);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

/** Upload a file as multipart form data. */
export async function upload<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  return request<T>(path, { method: "POST", body: form });
}

/** Fetch a file (with the X-User header, so the download is logged) and save it. */
export async function download(path: string, fallbackName: string) {
  const headers = new Headers({ "X-User": getUser() });
  const response = await fetch(`${API_BASE}${path}`, { headers });
  if (!response.ok) throw await errorFrom(response);
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
