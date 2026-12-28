import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Observable, switchMap } from 'rxjs';
import { ApiError } from '../../../core/api/api-error';
import { AuthService } from '../../../core/auth/auth.service';
import { MIN_PASSWORD_LENGTH, Role, ROLES } from '../../../core/auth/user.model';
import { ManagedUser, UserChanges, UserService } from './user.service';

@Component({
  selector: 'app-user-management',
  templateUrl: './user-management.html',
  styleUrl: '../settings-panel.scss',
})
export class UserManagement {
  private readonly userService = inject(UserService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly ownId = inject(AuthService).user()?.id;
  protected readonly roles = ROLES;
  protected readonly minLength = MIN_PASSWORD_LENGTH;
  protected readonly users = signal<readonly ManagedUser[]>([]);
  protected readonly error = signal<string | null>(null);
  /** The user whose new password is being entered. */
  protected readonly passwordFor = signal<ManagedUser | null>(null);

  constructor() {
    this.show(this.userService.list());
  }

  protected create(event: Event, form: HTMLFormElement, email: string, password: string): void {
    event.preventDefault();
    const role = new FormData(form).get('role') as Role;
    this.saveAndReload(this.userService.create(email, password, role), () => form.reset());
  }

  protected update(user: ManagedUser, changes: UserChanges): void {
    this.saveAndReload(this.userService.update(user.id, changes));
  }

  protected setPassword(event: Event, user: ManagedUser, password: string): void {
    event.preventDefault();
    this.saveAndReload(this.userService.update(user.id, { password }), () =>
      this.passwordFor.set(null),
    );
  }

  private saveAndReload(request: Observable<unknown>, onSaved?: () => void): void {
    this.show(
      request.pipe(
        switchMap(() => {
          onSaved?.();
          return this.userService.list();
        }),
      ),
    );
  }

  private show(users: Observable<readonly ManagedUser[]>): void {
    this.error.set(null);
    users.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (list) => this.users.set(list),
      error: (error: ApiError) => {
        this.error.set(error.message);
        // New objects redraw the table, so a rejected choice does not stay selected.
        this.users.update((list) => list.map((user) => ({ ...user })));
      },
    });
  }
}
