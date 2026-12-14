import { TextField } from "@mui/material";

import { fieldError } from "@/shared/api/fieldError";

import { MIN_PASSWORD, type NewPassword } from "./newPassword";

/** The new password, typed twice. The server has the last word on what is strong enough. */
export function NewPasswordFields({
  value,
  onChange,
  error,
}: {
  value: NewPassword;
  onChange: (value: NewPassword) => void;
  error: unknown;
}) {
  const differs = value.again !== "" && value.again !== value.password;
  const refused = fieldError(error, "new_password");
  return (
    <>
      <TextField
        type="password"
        label="New password"
        autoComplete="new-password"
        fullWidth
        required
        value={value.password}
        onChange={(e) => onChange({ ...value, password: e.target.value })}
        error={Boolean(refused)}
        helperText={refused ?? `At least ${MIN_PASSWORD} characters. Four words you remember are better than one difficult word.`}
        slotProps={{ htmlInput: { maxLength: 128 } }}
      />
      <TextField
        type="password"
        label="New password again"
        autoComplete="new-password"
        fullWidth
        required
        value={value.again}
        onChange={(e) => onChange({ ...value, again: e.target.value })}
        error={differs}
        helperText={differs ? "The two passwords are different." : undefined}
        slotProps={{ htmlInput: { maxLength: 128 } }}
      />
    </>
  );
}
