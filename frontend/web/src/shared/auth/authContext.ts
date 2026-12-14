import { createContext, useContext } from "react";

/** The signed-in session, whoever provides it. Screens and the API client use only this. */
export interface AuthSession {
  /** A valid access token for the Fortunex ERP API. */
  getToken: () => Promise<string>;
  signOut: () => void;
  /** Signed in with a Fortunex password, which the person can change here. */
  passwordLogin?: boolean;
  /** The server no longer accepts the session: ask for a new sign-in. */
  onSessionEnded?: () => void;
}

export const AuthContext = createContext<AuthSession | null>(null);

export function useAuth(): AuthSession {
  const session = useContext(AuthContext);
  if (!session) throw new Error("useAuth must be used inside a signed-in session");
  return session;
}
