/** Error envelope shared by all backend services: { detail, error_type, status_code }. */
export interface ApiErrorBody {
  detail?: string;
  error_type?: string;
  status_code?: number;
}

/** Normalized API error thrown by the client for any non-2xx response. */
export class ApiError extends Error {
  readonly status: number;
  readonly errorType: string;
  readonly body: ApiErrorBody | null;

  constructor(status: number, message: string, errorType = "ApiError", body: ApiErrorBody | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorType = errorType;
    this.body = body;
  }

  /** True when the failure is an authentication problem (expired/invalid token). */
  get isAuth(): boolean {
    return this.status === 401;
  }

  /** True when the caller lacks permission for the operation. */
  get isForbidden(): boolean {
    return this.status === 403;
  }

  /** True when the targeted subsystem is disabled or not running. */
  get isUnavailable(): boolean {
    return this.status === 503;
  }
}

/** Network-level failure (server unreachable, CORS, DNS). */
export class NetworkError extends Error {
  constructor(message = "Unable to reach the server.") {
    super(message);
    this.name = "NetworkError";
  }
}

/** Best-effort human-readable message for any thrown error. */
export function toErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof NetworkError) return error.message;
  if (error instanceof Error) return error.message;
  return "An unexpected error occurred.";
}
