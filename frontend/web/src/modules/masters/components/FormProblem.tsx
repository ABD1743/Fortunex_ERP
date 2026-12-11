import { Alert, AlertTitle } from "@mui/material";

import { ApiProblem } from "@/shared/api/problem";

/** An API error inside a form: the message, then every field error the server returned. */
export function FormProblem({ error, labels = {} }: { error: unknown; labels?: Record<string, string> }) {
  if (!error) return null;
  const problem = error instanceof ApiProblem ? error : undefined;
  const fields = Object.entries(problem?.fieldErrors ?? {});
  return (
    <Alert severity="error" role="alert">
      <AlertTitle>{problem ? problem.message : "Something went wrong."}</AlertTitle>
      {fields.map(([field, messages]) => (
        <div key={field}>
          {field !== "duplicates" && field !== "non_field_errors" && <strong>{labels[field] ?? field}: </strong>}
          {messages.join(" ")}
        </div>
      ))}
      {problem?.correlationId && <div>Reference: {problem.correlationId}</div>}
    </Alert>
  );
}
