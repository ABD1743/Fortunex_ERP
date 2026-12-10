import { ApiProblem, problemFromResponse } from "./problem";

export interface ApiClientOptions {
  baseUrl: string;
  /** Returns a fresh access token (MSAL acquireTokenSilent). */
  getToken: () => Promise<string>;
  /** Active company sent as X-Company-Id; undefined lets the server pick the default. */
  getCompanyId: () => string | undefined;
  fetchImpl?: typeof fetch;
}

export interface ApiClient {
  get<T>(path: string, init?: { signal?: AbortSignal }): Promise<T>;
  send<T>(method: "POST" | "PUT" | "PATCH" | "DELETE", path: string, body?: unknown): Promise<T>;
}

export function createApiClient(options: ApiClientOptions): ApiClient {
  const doFetch = options.fetchImpl ?? fetch.bind(globalThis);

  async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    if (!path.startsWith("/")) throw new Error(`API path must start with '/': ${path}`);
    const headers: Record<string, string> = {
      Accept: "application/json, application/problem+json",
      Authorization: `Bearer ${await options.getToken()}`,
    };
    const companyId = options.getCompanyId();
    if (companyId) headers["X-Company-Id"] = companyId;
    if (body !== undefined) headers["Content-Type"] = "application/json";

    let response: Response;
    try {
      response = await doFetch(`${options.baseUrl}${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
        credentials: "omit",
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiProblem({ status: 0, code: "network_error", title: "Cannot reach Fortunex ERP. Check your connection." });
    }
    if (!response.ok) throw await problemFromResponse(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  return {
    get: (path, init) => request("GET", path, undefined, init?.signal),
    send: (method, path, body) => request(method, path, body),
  };
}
