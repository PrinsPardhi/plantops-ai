import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { AuthService } from './auth.service';

/** Sends visitors to the sign-in page, and afterwards back to the page they wanted. */
export const signedInGuard: CanActivateFn = (_route, state) => {
  const router = inject(Router);
  return inject(AuthService)
    .restore()
    .pipe(
      map(
        (isSignedIn) =>
          isSignedIn || router.createUrlTree(['/login'], { queryParams: { returnUrl: state.url } }),
      ),
    );
};
