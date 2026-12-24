import { HttpErrorResponse } from '@angular/common/http';

/** Mirrors ErrorDetail in backend/app/schemas/error.py. */
export interface ErrorDetail {
  readonly code: string;
  readonly message: string;
  readonly request_id: string | null;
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
  const detail = readErrorDetail(response.error);
  if (detail) {
    return new ApiError(detail.message, detail.code, response.status, detail.request_id);
  }
  // Status 0 means that no response arrived: server down, network failure or blocked by CORS.
  if (response.status === 0) {
    return new ApiError('The API cannot be reached.', 'network_error', 0);
  }
  return new ApiError('The API returned an unexpected response.', 'unknown_error', response.status);
}

function readErrorDetail(body: unknown): ErrorDetail | null {
  const value = typeof body === 'string' ? parseJson(body) : body;
  if (typeof value !== 'object' || value === null || !('error' in value)) {
    return null;
  }
  const { error } = value;
  const isDetail =
    typeof error === 'object' && error !== null && 'code' in error && 'message' in error;
  return isDetail ? (error as ErrorDetail) : null;
}

/** Streaming requests ask for text, so their error bodies arrive as unparsed JSON. */
function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}
