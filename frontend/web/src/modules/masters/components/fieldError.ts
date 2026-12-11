import { ApiProblem } from "@/shared/api/problem";

/** The first server message for one field, for a TextField's helper text. */
export function fieldError(error: unknown, field: string): string | undefined {
  return error instanceof ApiProblem ? error.fieldErrors[field]?.[0] : undefined;
}
