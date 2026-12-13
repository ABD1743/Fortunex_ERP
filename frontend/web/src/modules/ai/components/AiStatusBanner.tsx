import { Alert, Button } from "@mui/material";
import { Link as RouterLink } from "react-router";

import { useAiStatus } from "../api";

/** Explains, once, why the AI model is not reading unknown layouts. Layout readers always run. */
export function AiStatusBanner() {
  const { data } = useAiStatus();
  if (!data) return null;
  if (!data.enabled) {
    return (
      <Alert
        severity="warning"
        action={
          <Button color="inherit" size="small" component={RouterLink} to="/ai/settings">
            Settings
          </Button>
        }
      >
        AI is switched off for this company. No documents are read automatically; enter them by hand.
      </Alert>
    );
  }
  if (data.provider === "none") {
    return (
      <Alert severity="info">
        No AI model is connected. Known buyer layouts are still read automatically; other documents wait for a
        person.
      </Alert>
    );
  }
  if (Number(data.spent_usd) >= Number(data.budget_usd)) {
    return (
      <Alert severity="warning">
        This month&apos;s AI budget (USD {data.budget_usd}) is used up. Unknown layouts wait for a person until next
        month or until the budget is raised.
      </Alert>
    );
  }
  return null;
}
