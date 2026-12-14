import { describe, expect, it } from "vitest";

import { loadConfig } from "./config";

describe("loadConfig", () => {
  const base = { VITE_ENTRA_CLIENT_ID: "cid", VITE_ENTRA_TENANT_ID: "tid", VITE_API_SCOPE: "api://x/access_as_user" };

  it("reads values and trims the API base URL", () => {
    expect(loadConfig({ ...base, VITE_API_BASE_URL: "https://erp.example/" }).apiBaseUrl).toBe("https://erp.example");
  });

  it("needs no Microsoft values where people sign in with a password", () => {
    expect(loadConfig({ VITE_PASSWORD_SIGN_IN: "true" })).toEqual({ entra: undefined, passwordSignIn: true, apiBaseUrl: "" });
    expect(loadConfig({ ...base, VITE_PASSWORD_SIGN_IN: "true" }).entra?.entraClientId).toBe("cid");
  });

  it("fails fast when a value is missing", () => {
    expect(() => loadConfig({ ...base, VITE_API_SCOPE: "" })).toThrow(/VITE_API_SCOPE/);
  });
});
