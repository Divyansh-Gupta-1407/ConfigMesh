/** An answer of the API that is not a success, or no answer at all (status 0). */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

interface ValidationProblem {
  loc: (string | number)[];
  msg: string;
}

export function describeProblem(status: number, body: unknown, retryAfter: string | null): string {
  const detail = body !== null && typeof body === "object" && "detail" in body ? body.detail : null;
  if (Array.isArray(detail)) {
    return (detail as ValidationProblem[])
      .map(({ loc, msg }) => {
        const field = loc.filter((part) => part !== "body").join(" › ");
        const text = msg.replace(/^Value error, /, "");
        return field ? `${field}: ${text}` : text;
      })
      .join("\n");
  }
  const message =
    typeof detail === "string" ? detail : `The server could not answer (error ${status}).`;
  return status === 429 && retryAfter ? `${message}. Try again in ${retryAfter} seconds.` : message;
}

export async function request<Result>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  body?: object,
): Promise<Result> {
  // The backend accepts the login cookie only together with this header.
  const headers: Record<string, string> = { "X-ConfigMesh-Dashboard": "1" };
  if (body) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : null,
    });
  } catch {
    throw new ApiError(0, "ConfigMesh cannot be reached. Check your connection and try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const retryAfter = response.headers.get("Retry-After");
    throw new ApiError(response.status, describeProblem(response.status, answer, retryAfter));
  }
  return answer as Result;
}
