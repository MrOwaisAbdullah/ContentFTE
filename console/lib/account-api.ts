import "server-only";
import { engineApiKey, engineBaseUrl } from "./env";
import { type EngineAccount, isRole, type SessionTokenUser } from "./users";

// Engine client for the console account routes (`/sdk/v1/console/*`). Unlike lib/engine.ts this is not
// tied to the selected site instance: accounts live in the engine database and the console calls with
// its master key. Never import this from client code (it reads ENGINE_API_KEY).

export class AccountApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const DEFAULT_TIMEOUT_MS = 10_000;

export interface AccountApiInit {
  method?: string;
  json?: unknown;
  timeoutMs?: number;
  /** The signed-in console user, stamped on engine audit rows (`X-Operator`). */
  actor?: string;
}

export async function accountApi<T = unknown>(path: string, init?: AccountApiInit): Promise<T> {
  const key = engineApiKey();
  const method = init?.method || (init?.json !== undefined ? "POST" : "GET");
  const headers: Record<string, string> = {};
  if (init?.json !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["X-Site-Key"] = key;
  if (init?.actor) headers["X-Operator"] = init.actor;
  let res: Response;
  try {
    res = await fetch(`${engineBaseUrl()}/sdk/v1/console${path}`, {
      method,
      cache: "no-store",
      signal: AbortSignal.timeout(init?.timeoutMs ?? DEFAULT_TIMEOUT_MS),
      headers,
      body: init?.json !== undefined ? JSON.stringify(init.json) : undefined,
    });
  } catch (e) {
    if (e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError")) {
      throw new AccountApiError(504, "The engine did not answer in time. Try again.");
    }
    throw new AccountApiError(503, "The engine is unreachable. Try again in a moment.");
  }
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const detail =
      (data as { detail?: string } | null)?.detail ||
      (data as { error?: string } | null)?.error ||
      text.slice(0, 200) ||
      `The engine answered ${res.status}.`;
    throw new AccountApiError(res.status, String(detail));
  }
  return data as T;
}

/** Build the cookie user for a database account returned by the engine. */
export function toSessionUser(account: EngineAccount): SessionTokenUser {
  if (!isRole(account.role)) throw new AccountApiError(500, "The engine returned an unknown role.");
  return { name: account.name, role: account.role, sv: account.session_version };
}
