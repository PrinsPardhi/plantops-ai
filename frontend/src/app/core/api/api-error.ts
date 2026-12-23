import { HttpErrorResponse } from '@angular/common/http';

/** Mirrors ErrorResponse in backend/app/schemas/error.py. */
interface ErrorResponseBody {
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly request_id: string | null;
  };
}

/** The only error type that features need to handle. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export function toApiError(response: HttpErrorResponse): ApiError {
  if (isErrorResponseBody(response.error)) {
    const { message, code, request_id } = response.error.error;
    return new ApiError(message, code, response.status, request_id);
  }
  // Status 0 means that no response arrived: server down, network failure or blocked by CORS.
  if (response.status === 0) {
    return new ApiError('The API cannot be reached.', 'network_error', 0);
  }
  return new ApiError('The API returned an unexpected response.', 'unknown_error', response.status);
}

function isErrorResponseBody(body: unknown): body is ErrorResponseBody {
  if (typeof body !== 'object' || body === null || !('error' in body)) {
    return false;
  }
  const { error } = body;
  return typeof error === 'object' && error !== null && 'code' in error && 'message' in error;
}
