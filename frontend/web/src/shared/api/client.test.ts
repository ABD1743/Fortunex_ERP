import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "./client";
import { ApiProblem } from "./problem";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

describe("createApiClient", () => {
  it("sends bearer token and active company", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    const api = createApiClient({ baseUrl: "https://erp.example", getToken: async () => "tok", getCompanyId: () => "c-1", fetchImpl });
    await expect(api.get("/api/v1/me")).resolves.toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("https://erp.example/api/v1/me");
    expect(init.headers.Authorization).toBe("Bearer tok");
    expect(init.headers["X-Company-Id"]).toBe("c-1");
    expect(init.credentials).toBe("omit");
  });

  it("omits company header when none is selected", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({}));
    const api = createApiClient({ baseUrl: "", getToken: async () => "t", getCompanyId: () => undefined, fetchImpl });
    await api.get("/api/v1/me");
    expect(fetchImpl.mock.calls[0]![1].headers["X-Company-Id"]).toBeUndefined();
  });

  it("turns problem+json into ApiProblem", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse({ status: 403, code: "company_not_accessible", title: "No access", correlation_id: "abc" }, 403),
    );
    const api = createApiClient({ baseUrl: "", getToken: async () => "t", getCompanyId: () => undefined, fetchImpl });
    const error = await api.get("/api/v1/me").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiProblem);
    expect((error as ApiProblem).code).toBe("company_not_accessible");
    expect((error as ApiProblem).correlationId).toBe("abc");
  });

  it("maps non-JSON gateway errors", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response("<html>bad gateway</html>", { status: 502, headers: { "X-Request-ID": "r-1" } }));
    const api = createApiClient({ baseUrl: "", getToken: async () => "t", getCompanyId: () => undefined, fetchImpl });
    const error = (await api.get("/x").catch((e: unknown) => e)) as ApiProblem;
    expect(error.code).toBe("service_unavailable");
    expect(error.correlationId).toBe("r-1");
  });

  it("reports network failures as a problem", async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const api = createApiClient({ baseUrl: "", getToken: async () => "t", getCompanyId: () => undefined, fetchImpl });
    const error = (await api.get("/x").catch((e: unknown) => e)) as ApiProblem;
    expect(error.code).toBe("network_error");
  });

  describe("upload", () => {
    class FakeXhr {
      static last: FakeXhr;
      headers: Record<string, string> = {};
      method = "";
      url = "";
      body: unknown;
      status = 0;
      statusText = "";
      responseText = "";
      responseType = "";
      upload: { onprogress: ((e: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } = {
        onprogress: null,
      };
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onabort: (() => void) | null = null;
      constructor() {
        FakeXhr.last = this;
      }
      open(method: string, url: string) {
        this.method = method;
        this.url = url;
      }
      setRequestHeader(name: string, value: string) {
        this.headers[name] = value;
      }
      send(body: unknown) {
        this.body = body;
      }
      abort() {
        this.onabort?.();
      }
      reply(status: number, body: unknown) {
        this.status = status;
        this.responseText = JSON.stringify(body);
        this.onload?.();
      }
    }
    const make = () =>
      createApiClient({
        baseUrl: "https://erp.example",
        getToken: async () => "tok",
        getCompanyId: () => "c-1",
        xhrImpl: FakeXhr as unknown as typeof XMLHttpRequest,
      });

    it("posts the form with token, company and progress", async () => {
      const progress: number[] = [];
      const form = new FormData();
      const pending = make().upload<{ id: string }>("/api/v1/documents/intake", form, { onProgress: (f) => progress.push(f) });
      await vi.waitFor(() => expect(FakeXhr.last.method).toBe("POST"));
      const xhr = FakeXhr.last;
      expect(xhr.url).toBe("https://erp.example/api/v1/documents/intake");
      expect(xhr.headers.Authorization).toBe("Bearer tok");
      expect(xhr.headers["X-Company-Id"]).toBe("c-1");
      expect(xhr.body).toBe(form);
      xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
      xhr.reply(201, { id: "b-1" });
      await expect(pending).resolves.toEqual({ id: "b-1" });
      expect(progress).toEqual([0.5]);
    });

    it("turns problems and oversized requests into ApiProblem", async () => {
      const pending = make().upload("/api/v1/documents/intake", new FormData());
      await vi.waitFor(() => expect(FakeXhr.last.method).toBe("POST"));
      FakeXhr.last.reply(400, { status: 400, code: "validation_failed", title: "Invalid" });
      expect(((await pending.catch((e: unknown) => e)) as ApiProblem).code).toBe("validation_failed");

      const big = make().upload("/api/v1/documents/intake", new FormData());
      await vi.waitFor(() => expect(FakeXhr.last.method).toBe("POST"));
      FakeXhr.last.status = 413;
      FakeXhr.last.responseText = "<html>too large</html>";
      FakeXhr.last.onload?.();
      expect(((await big.catch((e: unknown) => e)) as ApiProblem).code).toBe("file_too_large");
    });

    it("builds absolute URLs for browser links", () => {
      expect(make().url("/api/v1/documents/files/abc")).toBe("https://erp.example/api/v1/documents/files/abc");
    });
  });
});
