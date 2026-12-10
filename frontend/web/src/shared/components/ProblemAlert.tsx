import { Alert, AlertTitle } from "@mui/material";

import { ApiProblem } from "@/shared/api/problem";

/** Shows an API error to the user with the correlation id support needs. */
export function ProblemAlert({ error }: { error: unknown }) {
  if (!error) return null;
  const problem = error instanceof ApiProblem ? error : undefined;
  return (
    <Alert severity="error" role="alert">
      <AlertTitle>{problem ? problem.message : "Something went wrong."}</AlertTitle>
      {problem?.correlationId && <>Reference: {problem.correlationId}</>}
    </Alert>
  );
}
