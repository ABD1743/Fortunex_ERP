import { CircularProgress, Stack, Typography } from "@mui/material";

import { Logo } from "@/design-system/Logo";

export function Centered({ text }: { text: string }) {
  return (
    <Stack alignItems="center" justifyContent="center" spacing={2} sx={{ height: "100vh" }}>
      <Logo variant="stacked" height={130} sx={{ mb: 2 }} />
      <CircularProgress size={28} />
      <Typography color="text.secondary">{text}</Typography>
    </Stack>
  );
}
