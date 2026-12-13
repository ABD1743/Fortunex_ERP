import { Alert, Box, Button, List, ListItemButton, ListItemText, Paper, Typography } from "@mui/material";
import { type ReactNode, useEffect, useMemo, useState } from "react";

import { Logo } from "@/design-system/Logo";
import { activeCompanyStore } from "@/shared/api/activeCompanyStore";
import { AuthContext, type AuthSession } from "@/shared/auth/authContext";

import { Centered } from "../Centered";
import { demoPersonStore, type DemoPerson, loadPeople, tokenSource } from "./session";

/** Choose one of the demo people. Replaces Microsoft sign-in on a PC; never part of a build. */
export function LocalDemoSignIn({ children }: { children: ReactNode }) {
  const [email, setEmail] = useState(demoPersonStore.get);
  const session = useMemo<AuthSession | null>(
    () =>
      email
        ? {
            getToken: tokenSource(email),
            signOut: () => {
              demoPersonStore.set(null);
              activeCompanyStore.set(undefined);
              window.location.assign("/"); // a full load drops everything the last person saw
            },
          }
        : null,
    [email],
  );
  if (session) return <AuthContext.Provider value={session}>{children}</AuthContext.Provider>;
  return (
    <PeoplePicker
      onChoose={(person) => {
        demoPersonStore.set(person.email);
        setEmail(person.email);
      }}
    />
  );
}

function PeoplePicker({ onChoose }: { onChoose: (person: DemoPerson) => void }) {
  const [people, setPeople] = useState<DemoPerson[]>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    loadPeople().then(
      (rows) => current && setPeople(rows),
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [attempt]);

  if (failed) {
    return (
      <Box sx={{ maxWidth: 480, mx: "auto", mt: 12 }}>
        <Alert
          severity="error"
          action={
            <Button
              color="inherit"
              onClick={() => {
                setFailed(false);
                setAttempt((n) => n + 1);
              }}
            >
              Try again
            </Button>
          }
        >
          The demo server does not answer yet. Start it with scripts\local-demo.ps1.
        </Alert>
      </Box>
    );
  }
  if (!people) return <Centered text="Starting the demo…" />;
  return (
    <Paper sx={{ maxWidth: 480, mx: { xs: 2, sm: "auto" }, my: { xs: 2, sm: 8 }, p: { xs: 2, sm: 4 } }}>
      <Logo variant="stacked" height={140} sx={{ mx: "auto", mb: 3 }} />
      <Typography variant="h1" align="center">
        Fortunex ERP
      </Typography>
      <Typography color="text.secondary" align="center" sx={{ mt: 1 }}>
        Local demo on this computer. Choose who you are:
      </Typography>
      <List>
        {people.map((person) => (
          <ListItemButton key={person.email} onClick={() => onChoose(person)}>
            <ListItemText primary={person.name} secondary={person.job_title} />
          </ListItemButton>
        ))}
      </List>
    </Paper>
  );
}
