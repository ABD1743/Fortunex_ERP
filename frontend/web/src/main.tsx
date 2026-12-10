import { EventType, type AuthenticationResult } from "@azure/msal-browser";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./app/App";
import { loadConfig } from "./app/config";
import { createMsal } from "./app/msal";

async function start(): Promise<void> {
  const root = createRoot(document.getElementById("root")!);
  let config;
  try {
    config = loadConfig();
  } catch (error) {
    root.render(<p style={{ fontFamily: "Segoe UI, sans-serif", padding: 24 }}>{(error as Error).message}</p>);
    return;
  }
  const msal = createMsal(config);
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

  root.render(
    <StrictMode>
      <App msal={msal} config={config} />
    </StrictMode>,
  );
}

void start();
