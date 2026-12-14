import { Alert, Button, Paper, Stack, TextField, Typography } from "@mui/material";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { useApi } from "@/shared/api/apiContext";
import { ApiProblem } from "@/shared/api/problem";
import { useAuth } from "@/shared/auth/authContext";
import { isUsable } from "@/shared/auth/newPassword";
import { NewPasswordFields } from "@/shared/auth/NewPasswordFields";
import { changePassword, passwordSessionStore } from "@/shared/auth/passwordSession";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

const EMPTY = { password: "", again: "" };

/** Change one's own password. Microsoft passwords are changed at Microsoft. */
export function PasswordPage() {
  const { passwordLogin } = useAuth();
  const baseUrl = useApi().url("/").replace(/\/$/, "");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState(EMPTY);
  const change = useMutation({
    mutationFn: () => changePassword(baseUrl, passwordSessionStore.get()?.login ?? "", current, next.password),
    onSuccess: () => {
      setCurrent("");
      setNext(EMPTY);
    },
  });
  const onlyField = change.error instanceof ApiProblem && change.error.fieldErrors.new_password !== undefined;

  if (!passwordLogin) return <Alert severity="info">You sign in with Microsoft. Change your password there.</Alert>;
  return (
    <Stack spacing={2} sx={{ maxWidth: 480 }}>
      <Typography variant="h1">Change password</Typography>
      <Paper
        component="form"
        sx={{ p: 2 }}
        onSubmit={(event) => {
          event.preventDefault();
          change.mutate();
        }}
      >
        <Stack spacing={2}>
          <TextField
            type="password"
            label="Present password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
          <NewPasswordFields value={next} onChange={setNext} error={change.error} />
          {!onlyField && <ProblemAlert error={change.error} />}
          {change.isSuccess && <Alert severity="success">Your password is changed. Other devices are signed out.</Alert>}
          <Button type="submit" variant="contained" disabled={current === "" || !isUsable(next) || change.isPending}>
            Change password
          </Button>
        </Stack>
      </Paper>
    </Stack>
  );
}
