import { inject, Injectable, Signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, map, Observable, of, startWith, switchMap, timer } from 'rxjs';
import { ApiError } from '../api/api-error';
import { ApiService } from '../api/api.service';
import { ApiStatus, HealthResponse } from './health.model';

const POLL_INTERVAL_MS = 30_000;

/** Polls the backend once for the whole app; the header and dashboard share the result. */
@Injectable({ providedIn: 'root' })
export class HealthService {
  private readonly api = inject(ApiService);

  readonly status: Signal<ApiStatus> = toSignal(
    timer(0, POLL_INTERVAL_MS).pipe(
      switchMap(() => this.checkHealth()),
      startWith<ApiStatus>({ state: 'checking' }),
    ),
    { requireSync: true },
  );

  private checkHealth(): Observable<ApiStatus> {
    return this.api.get<HealthResponse>('/health').pipe(
      map((details): ApiStatus => ({ state: 'online', details })),
      // Caught here, inside switchMap, so that one failed check does not stop the polling.
      catchError((error: ApiError) => of<ApiStatus>({ state: 'offline', reason: error.message })),
    );
  }
}
