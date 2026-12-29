import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ApiError } from '../../../core/api/api-error';
import { AuthService } from '../../../core/auth/auth.service';
import { MIN_PASSWORD_LENGTH } from '../../../core/auth/user.model';

@Component({
  selector: 'app-change-password',
  template: `
    <section class="card">
      <h2>Your password</h2>
      <p class="note">You are signed in as {{ auth.user()?.email }} ({{ auth.user()?.role }}).</p>
      <form #form (submit)="change($event, form, current.value, next.value)">
        <div>
          <label for="current-password">Current password</label>
          <input
            #current
            id="current-password"
            type="password"
            autocomplete="current-password"
            maxlength="128"
            required
          />
        </div>
        <div>
          <label for="next-password">New password</label>
          <input
            #next
            id="next-password"
            type="password"
            autocomplete="new-password"
            [minLength]="minLength"
            maxlength="128"
            required
          />
        </div>
        <button type="submit" class="primary">Change password</button>
      </form>
      @if (message(); as text) {
        <p role="status" class="success">{{ text }}</p>
      }
      @if (error(); as text) {
        <p class="error" role="alert">{{ text }}</p>
      }
    </section>
  `,
  styleUrl: '../settings-panel.scss',
})
export class ChangePassword {
  private readonly destroyRef = inject(DestroyRef);

  protected readonly auth = inject(AuthService);
  protected readonly minLength = MIN_PASSWORD_LENGTH;
  protected readonly message = signal<string | null>(null);
  protected readonly error = signal<string | null>(null);

  protected change(event: Event, form: HTMLFormElement, current: string, next: string): void {
    event.preventDefault();
    this.message.set(null);
    this.error.set(null);
    this.auth
      .changePassword(current, next)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          form.reset();
          this.message.set('Your password was changed. Other devices are signed out.');
        },
        error: (error: ApiError) => this.error.set(error.message),
      });
  }
}
