import { EventType, type AuthenticationResult } from "@azure/msal-browser";
import { type ReactNode, StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./app/App";
import { loadConfig } from "./app/config";
import { EntraSignIn } from "./app/EntraSignIn";
import { createMsal } from "./app/msal";
import { SignInGate } from "./app/signin/SignInGate";

async function start(): Promise<void> {
  const root = createRoot(document.getElementById("root")!);
  // Local demo without Microsoft sign-in: the dev server in its own mode only (npm run dev:localdemo).
  // ``DEV`` is false in every build, so this branch and the module behind it never ship.
  if (import.meta.env.DEV && import.meta.env.MODE === "localdemo") {
    const { LocalDemoSignIn } = await import("./app/localdemo/LocalDemoSignIn");
    root.render(
      <StrictMode>
        <App apiBaseUrl="" signIn={(app) => <LocalDemoSignIn>{app}</LocalDemoSignIn>} />
      </StrictMode>,
    );
    return;
  }
  let config;
  try {
    config = loadConfig();
  } catch (error) {
    root.render(<p style={{ fontFamily: "Segoe UI, sans-serif", padding: 24 }}>{(error as Error).message}</p>);
    return;
  }
  const { entra, passwordSignIn, apiBaseUrl } = config;
  if (!entra) {
    root.render(
      <StrictMode>
        <App apiBaseUrl={apiBaseUrl} signIn={(app) => <SignInGate apiBaseUrl={apiBaseUrl}>{app}</SignInGate>} />
      </StrictMode>,
    );
    return;
  }
  const msal = createMsal(entra);
  await msal.initialize();
  const result = await msal.handleRedirectPromise();
  if (result?.account) msal.setActiveAccount(result.account);
  else if (!msal.getActiveAccount() && msal.getAllAccounts()[0]) msal.setActiveAccount(msal.getAllAccounts()[0]!);
  msal.addEventCallback((event) => {
    if (event.eventType === EventType.LOGIN_SUCCESS) {
      const account = (event.payload as AuthenticationResult | null)?.account;
      if (account) msal.setActiveAccount(account);
    }
  });

  const withMicrosoft = (app: ReactNode) => (
    <EntraSignIn msal={msal} config={entra}>
      {app}
    </EntraSignIn>
  );
  root.render(
    <StrictMode>
      <App
        apiBaseUrl={apiBaseUrl}
        signIn={(app) =>
          passwordSignIn ? (
            <SignInGate apiBaseUrl={apiBaseUrl} microsoft={{ signedIn: msal.getActiveAccount() !== null, wrap: withMicrosoft }}>
              {app}
            </SignInGate>
          ) : (
            withMicrosoft(app)
          )
        }
      />
    </StrictMode>,
  );
}

void start();
