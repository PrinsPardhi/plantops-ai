/** Mirrors HealthResponse in backend/app/schemas/health.py. */
export interface HealthResponse {
  readonly status: 'ok';
  readonly service: string;
  readonly version: string;
  readonly environment: string;
}

/** A union of states, so `details` can only be read when the API is online. */
export type ApiStatus =
  | { readonly state: 'checking' }
  | { readonly state: 'online'; readonly details: HealthResponse }
  | { readonly state: 'offline'; readonly reason: string };
