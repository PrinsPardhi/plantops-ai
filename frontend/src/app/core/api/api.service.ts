import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { catchError, Observable, throwError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { toApiError } from './api-error';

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
    return this.http
      .get<T>(`${environment.apiBaseUrl}${path}`)
      .pipe(catchError((error: HttpErrorResponse) => throwError(() => toApiError(error))));
  }
}
