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
});
