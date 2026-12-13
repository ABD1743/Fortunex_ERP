/** Tokens of the local demo's own sign-in (backend/localdemo). Development server only. */
export interface DemoPerson {
  email: string;
  name: string;
  job_title: string;
}

interface DemoToken {
  access_token: string;
  expires_at: number; // Unix seconds
}

const STORAGE_KEY = "fx.localdemo.person";
const RENEW_BEFORE_S = 60;

export const demoPersonStore = {
  get: (): string | null => sessionStorage.getItem(STORAGE_KEY),
  set: (email: string | null): void => {
    if (email) sessionStorage.setItem(STORAGE_KEY, email);
    else sessionStorage.removeItem(STORAGE_KEY);
  },
};

export async function loadPeople(fetchImpl: typeof fetch = fetch): Promise<DemoPerson[]> {
  const response = await fetchImpl("/localdemo/people");
  if (!response.ok) throw new Error(`The demo server answered ${response.status}.`);
  return ((await response.json()) as { people: DemoPerson[] }).people;
}

/** A token source for one person: asks once, keeps the token until shortly before it expires. */
export function tokenSource(email: string, fetchImpl: typeof fetch = fetch, now: () => number = Date.now) {
  let current: Promise<DemoToken> | undefined;
  const request = async (): Promise<DemoToken> => {
    const response = await fetchImpl("/localdemo/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    if (!response.ok) throw new Error(`The demo sign-in answered ${response.status}.`);
    return (await response.json()) as DemoToken;
  };
  return async (): Promise<string> => {
    const held = await current?.catch(() => undefined);
    if (!held || held.expires_at - RENEW_BEFORE_S <= now() / 1000) current = request();
    return (await current!).access_token;
  };
}
