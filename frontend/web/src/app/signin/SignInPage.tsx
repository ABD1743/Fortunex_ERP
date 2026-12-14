import { Alert, Button, Divider, Paper, Stack, TextField, Typography } from "@mui/material";
import { type FormEvent, useState } from "react";

import { Logo } from "@/design-system/Logo";
import { ApiProblem } from "@/shared/api/problem";
import { isUsable } from "@/shared/auth/newPassword";
import { NewPasswordFields } from "@/shared/auth/NewPasswordFields";
import { changePassword, signIn } from "@/shared/auth/passwordSession";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

interface Props {
  apiBaseUrl: string;
  /** Offered when the company's Microsoft sign-in is set up. */
  onMicrosoft?: () => void;
}

/** Employee ID or e-mail and password; a first password leads on to choosing one's own. */
export function SignInPage({ apiBaseUrl, onMicrosoft }: Props) {
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [next, setNext] = useState({ password: "", again: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (choosing) await changePassword(apiBaseUrl, login.trim(), password, next.password);
      else await signIn(apiBaseUrl, login.trim(), password);
    } catch (problem) {
      if (problem instanceof ApiProblem && problem.code === "password_change_required") {
        setChoosing(true);
      } else {
        setError(problem);
        if (!choosing) setPassword("");
      }
      setBusy(false);
    }
  };
  const ready = login.trim() !== "" && password !== "" && (!choosing || isUsable(next));
  const fieldProblem = error instanceof ApiProblem && error.fieldErrors.new_password !== undefined;

  return (
    <Paper
      component="form"
      onSubmit={(event) => void submit(event)}
      sx={{ maxWidth: 420, mx: { xs: 2, sm: "auto" }, my: { xs: 2, sm: 8 }, p: { xs: 2, sm: 4 } }}
    >
      <Stack spacing={2}>
        <Logo variant="stacked" height={140} sx={{ mx: "auto", mb: 1 }} />
        <Typography variant="h1" align="center">
          {choosing ? "Choose your password" : "Sign in to Fortunex ERP"}
        </Typography>
        {choosing && <Alert severity="info">This was your first password. Choose your own; nobody else will know it.</Alert>}
        <TextField
          label="Employee ID or e-mail"
          autoComplete="username"
          autoFocus
          required
          disabled={choosing}
          value={login}
          onChange={(e) => setLogin(e.target.value)}
        />
        {choosing ? (
          <NewPasswordFields value={next} onChange={setNext} error={error} />
        ) : (
          <TextField
            type="password"
            label="Password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 128 } }}
          />
        )}
        {!fieldProblem && <ProblemAlert error={error} />}
        <Button type="submit" variant="contained" size="large" disabled={!ready || busy}>
          {choosing ? "Save and go on" : "Sign in"}
        </Button>
        {choosing ? (
          <Button
            onClick={() => {
              setChoosing(false);
              setPassword("");
              setNext({ password: "", again: "" });
              setError(null);
            }}
          >
            Back
          </Button>
        ) : (
          <>
            {onMicrosoft && (
              <>
                <Divider>or</Divider>
                <Button variant="outlined" size="large" onClick={onMicrosoft}>
                  Sign in with Microsoft
                </Button>
              </>
            )}
            <Typography variant="body2" color="text.secondary" align="center">
              Forgotten your password? Ask IT for a new first password.
            </Typography>
          </>
        )}
      </Stack>
    </Paper>
  );
}
