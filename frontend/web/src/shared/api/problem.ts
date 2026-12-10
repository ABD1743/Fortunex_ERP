/** RFC 9457 problem details, the single error shape of the Fortunex API. */
export interface ProblemBody {
  type?: string;
  title: string;
  status: number;
  code: string;
  detail?: string;
  errors?: Record<string, string[]>;
  correlation_id?: string;
}

export class ApiProblem extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: Record<string, string[]>;
  readonly correlationId: string | undefined;

  constructor(body: ProblemBody) {
    super(body.detail ?? body.title);
    this.name = "ApiProblem";
    this.status = body.status;
    this.code = body.code;
    this.fieldErrors = body.errors ?? {};
    this.correlationId = body.correlation_id;
  }
}

export function isProblemBody(value: unknown): value is ProblemBody {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as ProblemBody).status === "number" &&
    typeof (value as ProblemBody).code === "string" &&
    typeof (value as ProblemBody).title === "string"
  );
}

/** Build an ApiProblem from any failed response, even one that is not problem+json (e.g. a proxy 502). */
export async function problemFromResponse(response: Response): Promise<ApiProblem> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = undefined;
  }
  if (isProblemBody(body)) return new ApiProblem(body);
  return new ApiProblem({
    status: response.status,
    code: response.status >= 500 ? "service_unavailable" : "http_error",
    title: response.status >= 500 ? "The service is unavailable. Try again shortly." : response.statusText,
    correlation_id: response.headers.get("X-Request-ID") ?? undefined,
  });
}
