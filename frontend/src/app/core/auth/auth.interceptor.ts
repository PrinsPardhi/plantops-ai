import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { AuthService } from './auth.service';

/** Sends the token with every API request, and opens the sign-in page once it has expired. */
export const authInterceptor: HttpInterceptorFn = (request, next) => {
  // The token must never reach another server.
  if (!request.url.startsWith(`${environment.apiBaseUrl}/`)) {
    return next(request);
  }
  const auth = inject(AuthService);
  const router = inject(Router);
  const token = auth.token;
  const authorized = token
    ? request.clone({ setHeaders: { Authorization: `Bearer ${token}` } })
    : request;
  // A wrong password also answers 401. The page that asked for it shows the message.
  const isAuthRequest = request.url.startsWith(`${environment.apiBaseUrl}/auth/`);

  return next(authorized).pipe(
    tap({
      error: (error: unknown) => {
        if (error instanceof HttpErrorResponse && error.status === 401 && !isAuthRequest) {
          auth.signOut(router.url);
        }
      },
    }),
  );
};
