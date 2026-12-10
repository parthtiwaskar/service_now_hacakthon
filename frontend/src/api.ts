import type { Student } from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const KEY = "demo-session";

export type Session = { token: string; student: Student };

export const loadSession = (): Session | null => JSON.parse(sessionStorage.getItem(KEY) ?? "null");
export const saveSession = (session: Session | null) =>
  session ? sessionStorage.setItem(KEY, JSON.stringify(session)) : sessionStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

export async function api<T>(path: string, body?: unknown, method?: "GET" | "POST"): Promise<T> {
  const session = loadSession();
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      headers: {
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(session ? { Authorization: `Bearer ${session.token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(60_000),
    });
  } catch {
    throw new ApiError(0, "Could not reach the support service. Check your connection and try again.");
  }
  if (response.status === 401) {
    saveSession(null);
    window.location.assign("/");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const fields: Record<string, string> = detail?.fields ?? {};
    const message =
      typeof detail === "string" ? detail : Object.values(fields)[0] ?? "Something went wrong. Please try again.";
    throw new ApiError(response.status, message, fields);
  }
  return data as T;
}
