/** Build-time configuration (Vite env). Fails fast with a clear message when something is missing. */
export interface EntraConfig {
  entraClientId: string;
  entraTenantId: string;
  apiScope: string;
}

export interface AppConfig {
  /** Microsoft sign-in. Absent only where people sign in with a password. */
  entra?: EntraConfig;
  /** Sign-in with employee ID and password (the API's PASSWORD_SIGN_IN). */
  passwordSignIn: boolean;
  apiBaseUrl: string;
}

function required(name: string, value: string | undefined): string {
  if (!value || value.trim() === "") {
    throw new Error(`Missing configuration ${name}. Copy frontend/web/.env.example to .env.local.`);
  }
  return value.trim();
}

export function loadConfig(env: Record<string, string | undefined> = import.meta.env): AppConfig {
  const passwordSignIn = env.VITE_PASSWORD_SIGN_IN === "true";
  const entra =
    passwordSignIn && !env.VITE_ENTRA_CLIENT_ID
      ? undefined
      : {
          entraClientId: required("VITE_ENTRA_CLIENT_ID", env.VITE_ENTRA_CLIENT_ID),
          entraTenantId: required("VITE_ENTRA_TENANT_ID", env.VITE_ENTRA_TENANT_ID),
          apiScope: required("VITE_API_SCOPE", env.VITE_API_SCOPE),
        };
  return {
    entra,
    passwordSignIn,
    apiBaseUrl: (env.VITE_API_BASE_URL ?? "").replace(/\/+$/, ""),
  };
}
