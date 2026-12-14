import { type ReactNode, useMemo, useState, useSyncExternalStore } from "react";

import { activeCompanyStore } from "@/shared/api/activeCompanyStore";
import { AuthContext, type AuthSession } from "@/shared/auth/authContext";
import { passwordSessionStore, signOut } from "@/shared/auth/passwordSession";

import { SignInPage } from "./SignInPage";

interface Props {
  apiBaseUrl: string;
  /** Wraps the application in Microsoft sign-in; absent where Entra ID is not set up. */
  microsoft?: { signedIn: boolean; wrap: (app: ReactNode) => ReactNode };
  children: ReactNode;
}

/** A full load drops everything the last person saw. */
function leave(): void {
  activeCompanyStore.set(undefined);
  window.location.assign("/");
}

/** Lets people in by password, or hands them to Microsoft. */
export function SignInGate({ apiBaseUrl, microsoft, children }: Props) {
  const held = useSyncExternalStore(passwordSessionStore.subscribe, passwordSessionStore.get);
  const [useMicrosoft, setUseMicrosoft] = useState(microsoft?.signedIn ?? false);
  const signedIn = held !== null;
  // Reads the token each time: changing the password replaces it without a new sign-in.
  const session = useMemo<AuthSession>(
    () => ({
      passwordLogin: true,
      getToken: () => {
        const current = passwordSessionStore.get();
        if (current) return Promise.resolve(current.token);
        passwordSessionStore.set(null);
        return Promise.reject(new Error("The session has ended."));
      },
      signOut: () => void signOut(apiBaseUrl).finally(leave),
      onSessionEnded: () => passwordSessionStore.set(null),
    }),
    [apiBaseUrl],
  );
  if (signedIn) return <AuthContext.Provider value={session}>{children}</AuthContext.Provider>;
  if (microsoft && useMicrosoft) return microsoft.wrap(children);
  return <SignInPage apiBaseUrl={apiBaseUrl} onMicrosoft={microsoft ? () => setUseMicrosoft(true) : undefined} />;
}
