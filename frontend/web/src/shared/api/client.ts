import { ApiProblem, isProblemBody, problemFromResponse } from "./problem";

export interface ApiClientOptions {
  baseUrl: string;
  /** Returns a fresh access token (MSAL acquireTokenSilent). */
  getToken: () => Promise<string>;
  /** Active company sent as X-Company-Id; undefined lets the server pick the default. */
  getCompanyId: () => string | undefined;
  /** The server answered 401: the session is over. */
  onUnauthorized?: () => void;
  fetchImpl?: typeof fetch;
  /** XMLHttpRequest constructor for uploads (fetch cannot report upload progress). */
  xhrImpl?: typeof XMLHttpRequest;
}

export interface UploadOptions {
  /** Called with 0–1 as the body is sent. */
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
}

export interface ApiClient {
  get<T>(path: string, init?: { signal?: AbortSignal }): Promise<T>;
  send<T>(method: "POST" | "PUT" | "PATCH" | "DELETE", path: string, body?: unknown): Promise<T>;
  /** POST multipart/form-data (files), reporting progress. */
  upload<T>(path: string, form: FormData, options?: UploadOptions): Promise<T>;
  /** Absolute URL of an API path, for links the browser opens itself (signed downloads). */
  url(path: string): string;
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
    if (response.status === 401) options.onUnauthorized?.();
    if (!response.ok) throw await problemFromResponse(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  async function upload<T>(path: string, form: FormData, { onProgress, signal }: UploadOptions = {}): Promise<T> {
    if (!path.startsWith("/")) throw new Error(`API path must start with '/': ${path}`);
    const token = await options.getToken();
    const companyId = options.getCompanyId();
    const Xhr = options.xhrImpl ?? XMLHttpRequest;
    return new Promise<T>((resolve, reject) => {
      const xhr = new Xhr();
      xhr.open("POST", `${options.baseUrl}${path}`);
      xhr.setRequestHeader("Accept", "application/json, application/problem+json");
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      if (companyId) xhr.setRequestHeader("X-Company-Id", companyId);
      xhr.responseType = "text";
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
      };
      xhr.onerror = () =>
        reject(new ApiProblem({ status: 0, code: "network_error", title: "Cannot reach Fortunex ERP. Check your connection." }));
      xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
      xhr.onload = () => {
        let body: unknown;
        try {
          body = xhr.responseText ? JSON.parse(xhr.responseText) : undefined;
        } catch {
          body = undefined;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(body as T);
          return;
        }
        if (xhr.status === 401) options.onUnauthorized?.();
        reject(
          isProblemBody(body)
            ? new ApiProblem(body)
            : new ApiProblem({
                status: xhr.status,
                code: xhr.status === 413 ? "file_too_large" : xhr.status >= 500 ? "service_unavailable" : "http_error",
                title:
                  xhr.status === 413
                    ? "The files are too large to upload together. Upload fewer at a time."
                    : xhr.status >= 500
                      ? "The service is unavailable. Try again shortly."
                      : xhr.statusText || "The upload failed.",
              }),
        );
      };
      if (signal) {
        if (signal.aborted) {
          reject(new DOMException("Upload cancelled", "AbortError"));
          return;
        }
        signal.addEventListener("abort", () => xhr.abort(), { once: true });
      }
      xhr.send(form);
    });
  }

  return {
    get: (path, init) => request("GET", path, undefined, init?.signal),
    send: (method, path, body) => request(method, path, body),
    upload,
    url: (path) => {
      if (!path.startsWith("/")) throw new Error(`API path must start with '/': ${path}`);
      return `${options.baseUrl}${path}`;
    },
  };
}
