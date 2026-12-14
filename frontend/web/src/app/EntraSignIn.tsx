import { InteractionRequiredAuthError, InteractionType, type PublicClientApplication } from "@azure/msal-browser";
import { MsalAuthenticationTemplate, MsalProvider } from "@azure/msal-react";
import { type ReactNode, useMemo } from "react";

import { AuthContext, type AuthSession } from "@/shared/auth/authContext";

import { Centered } from "./Centered";
import type { EntraConfig } from "./config";

/** Microsoft Entra ID sign-in (MSAL, redirect flow) around the application. */
export function EntraSignIn({
  msal,
  config,
  children,
}: {
  msal: PublicClientApplication;
  config: EntraConfig;
  children: ReactNode;
}) {
  const session = useMemo<AuthSession>(
    () => ({
      getToken: async () => {
        const account = msal.getActiveAccount() ?? msal.getAllAccounts()[0];
        if (!account) throw new Error("No signed-in account");
        const request = { scopes: [config.apiScope], account };
        try {
          return (await msal.acquireTokenSilent(request)).accessToken;
        } catch (error) {
          if (error instanceof InteractionRequiredAuthError) {
            await msal.acquireTokenRedirect(request);
          }
          throw error;
        }
      },
      signOut: () => void msal.logoutRedirect(),
    }),
    [msal, config.apiScope],
  );

  return (
    <MsalProvider instance={msal}>
      <MsalAuthenticationTemplate
        interactionType={InteractionType.Redirect}
        authenticationRequest={{ scopes: [config.apiScope] }}
        loadingComponent={() => <Centered text="Signing you in…" />}
        errorComponent={({ error }) => <Centered text={`Sign-in failed: ${error?.errorMessage ?? "unknown error"}`} />}
      >
        <AuthContext.Provider value={session}>{children}</AuthContext.Provider>
      </MsalAuthenticationTemplate>
    </MsalProvider>
  );
}
