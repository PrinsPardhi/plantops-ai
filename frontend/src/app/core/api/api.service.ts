import {
  HttpClient,
  HttpDownloadProgressEvent,
  HttpErrorResponse,
  HttpEvent,
  HttpEventType,
} from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { catchError, concatMap, defer, Observable, throwError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { toApiError } from './api-error';
import { ServerSentEventReader } from './server-sent-events';

/**
 * The single gateway to the backend. Feature services use it instead of HttpClient,
 * so the base URL and error handling live in one place.
 *
 * Example: this.api.get<HealthResponse>('/health')
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  get<T>(path: string): Observable<T> {
    return this.http.get<T>(this.url(path)).pipe(catchError(rethrowAsApiError));
  }

  post<T>(path: string, body: unknown): Observable<T> {
    return this.http.post<T>(this.url(path), body).pipe(catchError(rethrowAsApiError));
  }

  patch<T>(path: string, body: unknown): Observable<T> {
    return this.http.patch<T>(this.url(path), body).pipe(catchError(rethrowAsApiError));
  }

  delete(path: string): Observable<void> {
    return this.http.delete<void>(this.url(path)).pipe(catchError(rethrowAsApiError));
  }

  /** Emits every server-sent event as it arrives. Unsubscribing cancels the request. */
  postStream<T>(path: string, body: unknown): Observable<T> {
    // defer gives every subscriber its own reader.
    return defer(() => {
      const reader = new ServerSentEventReader<T>();
      return this.http
        .post(this.url(path), body, {
          observe: 'events',
          reportProgress: true,
          responseType: 'text',
        })
        .pipe(
          concatMap((event) => reader.read(receivedText(event))),
          catchError(rethrowAsApiError),
        );
    });
  }

  private url(path: string): string {
    return `${environment.apiBaseUrl}${path}`;
  }
}

function receivedText(event: HttpEvent<string>): string {
  switch (event.type) {
    case HttpEventType.DownloadProgress:
      return (event as HttpDownloadProgressEvent).partialText ?? '';
    case HttpEventType.Response:
      return event.body ?? '';
    default:
      return '';
  }
}

function rethrowAsApiError(error: unknown): Observable<never> {
  return throwError(() => (error instanceof HttpErrorResponse ? toApiError(error) : error));
}
