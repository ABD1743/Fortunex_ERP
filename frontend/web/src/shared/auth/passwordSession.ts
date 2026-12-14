import { ApiProblem, problemFromResponse } from "@/shared/api/problem";

/**
 * The session of who signed in with an employee ID and a password. Kept in sessionStorage, like
 * Microsoft's tokens: it goes when the tab closes. The password is never kept.
 */
export interface PasswordSession {
  token: string;
  expiresAt: number; // milliseconds
  login: string;
}

const STORAGE_KEY = "fx.session";
const listeners = new Set<() => void>();
let held: { raw: string | null; session: PasswordSession | null } = { raw: null, session: null };

function parse(raw: string | null): PasswordSession | null {
  try {
    return raw ? (JSON.parse(raw) as PasswordSession) : null;
  } catch {
    return null;
  }
}

function read(): PasswordSession | null {
  const raw = sessionStorage.getItem(STORAGE_KEY);
  if (raw !== held.raw) {
    held = { raw, session: parse(raw) };
  }
  return held.session && held.session.expiresAt > Date.now() ? held.session : null;
}

export const passwordSessionStore = {
  get: read,
  set(session: PasswordSession | null): void {
    if (session) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    else sessionStorage.removeItem(STORAGE_KEY);
    listeners.forEach((tell) => tell());
  },
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

async function ask(url: string, login: string, body: Record<string, string>): Promise<void> {
  let response: Response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json, application/problem+json" },
      body: JSON.stringify({ login, ...body }),
      credentials: "omit",
    });
  } catch {
    throw new ApiProblem({ status: 0, code: "network_error", title: "Cannot reach Fortunex ERP. Check your connection." });
  }
  if (!response.ok) throw await problemFromResponse(response);
  const answer = (await response.json()) as { access_token: string; expires_at: string };
  passwordSessionStore.set({ token: answer.access_token, expiresAt: Date.parse(answer.expires_at), login });
}

export const signIn = (baseUrl: string, login: string, password: string): Promise<void> =>
  ask(`${baseUrl}/api/v1/auth/sign-in`, login, { password });

/** With a first password or the present one. Opens a new session and ends all others. */
export const changePassword = (baseUrl: string, login: string, password: string, newPassword: string): Promise<void> =>
  ask(`${baseUrl}/api/v1/auth/change-password`, login, { password, new_password: newPassword });

export async function signOut(baseUrl: string): Promise<void> {
  const session = read();
  passwordSessionStore.set(null);
  if (!session) return;
  // The server's session ends too; if it cannot be reached now, it runs out by itself.
  await fetch(`${baseUrl}/api/v1/auth/sign-out`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.token}` },
    credentials: "omit",
  }).catch(() => undefined);
}
