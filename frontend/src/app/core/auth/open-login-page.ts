import { DOCUMENT, inject, InjectionToken } from '@angular/core';

/**
 * Loads the sign-in page from scratch instead of using the router. This clears everything in
 * memory, such as chat answers, so the next person at this computer cannot see it.
 */
export const OPEN_LOGIN_PAGE = new InjectionToken<(returnUrl?: string) => void>('OpenLoginPage', {
  providedIn: 'root',
  factory: () => {
    const { location } = inject(DOCUMENT);
    return (returnUrl) => {
      const query = returnUrl ? `?${new URLSearchParams({ returnUrl })}` : '';
      location.assign(`/login${query}`);
    };
  },
});
