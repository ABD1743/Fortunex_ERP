import { CircularProgress, Stack, Typography } from "@mui/material";

export function Centered({ text }: { text: string }) {
  return (
    <Stack alignItems="center" justifyContent="center" spacing={2} sx={{ height: "100vh" }}>
      <CircularProgress size={28} />
      <Typography color="text.secondary">{text}</Typography>
    </Stack>
  );
}
