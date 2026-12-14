import { type Configuration, LogLevel, PublicClientApplication } from "@azure/msal-browser";

import type { EntraConfig } from "./config";

/**
 * MSAL for the "Fortunex ERP Web" single-page app registration.
 * Tokens are cached in sessionStorage (cleared when the tab closes) rather than localStorage,
 * which limits exposure on shared office PCs.
 */
export function createMsal(config: EntraConfig): PublicClientApplication {
  const msalConfig: Configuration = {
    auth: {
      clientId: config.entraClientId,
      authority: `https://login.microsoftonline.com/${config.entraTenantId}`,
      redirectUri: window.location.origin,
      postLogoutRedirectUri: window.location.origin,
    },
    cache: { cacheLocation: "sessionStorage" },
    system: {
      loggerOptions: {
        logLevel: LogLevel.Warning,
        piiLoggingEnabled: false,
        loggerCallback: (level, message, containsPii) => {
          if (!containsPii && level <= LogLevel.Warning) console.warn(message);
        },
      },
    },
  };
  return new PublicClientApplication(msalConfig);
}
