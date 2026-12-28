import { computed, inject, Injectable, signal } from '@angular/core';
import { catchError, map, Observable, of, tap } from 'rxjs';
import { ApiError } from '../api/api-error';
import { ApiService } from '../api/api.service';
import { OPEN_LOGIN_PAGE } from './open-login-page';
import { CurrentUser, LoginResponse, Permission } from './user.model';

const TOKEN_KEY = 'plantops-token';

/**
 * Knows who is signed in. Hiding buttons with `can()` is only a convenience for the user:
 * the API checks every permission itself.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly api = inject(ApiService);
  private readonly openLoginPage = inject(OPEN_LOGIN_PAGE);
  private readonly currentUser = signal<CurrentUser | null>(null);

  readonly user = this.currentUser.asReadonly();
  readonly canManageDocuments = computed(() => this.can('manage_documents'));
  readonly canManageUsers = computed(() => this.can('manage_users'));

  /** Kept in sessionStorage: it survives a reload, and is gone when the tab is closed. */
  get token(): string | null {
    return sessionStorage.getItem(TOKEN_KEY);
  }

  signIn(email: string, password: string): Observable<LoginResponse> {
    return this.api
      .post<LoginResponse>('/auth/login', { email, password })
      .pipe(tap((response) => this.remember(response)));
  }

  changePassword(currentPassword: string, newPassword: string): Observable<LoginResponse> {
    const body = { current_password: currentPassword, new_password: newPassword };
    // The old token stops working, so the API sends a new one.
    return this.api
      .post<LoginResponse>('/auth/password', body)
      .pipe(tap((response) => this.remember(response)));
  }

  /** After a reload only the token is left. Asks the API whom it belongs to. */
  restore(): Observable<boolean> {
    if (this.user()) {
      return of(true);
    }
    if (!this.token) {
      return of(false);
    }
    return this.api.get<CurrentUser>('/auth/me').pipe(
      tap((user) => this.currentUser.set(user)),
      map(() => true),
      catchError((error: ApiError) => {
        if (error.status === 401) {
          sessionStorage.removeItem(TOKEN_KEY);
        }
        return of(false);
      }),
    );
  }

  signOut(returnUrl?: string): void {
    sessionStorage.removeItem(TOKEN_KEY);
    this.openLoginPage(returnUrl);
  }

  private can(permission: Permission): boolean {
    return this.user()?.permissions.includes(permission) ?? false;
  }

  private remember(response: LoginResponse): void {
    sessionStorage.setItem(TOKEN_KEY, response.access_token);
    this.currentUser.set(response.user);
  }
}
