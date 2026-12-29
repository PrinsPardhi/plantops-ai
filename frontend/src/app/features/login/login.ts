import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { finalize } from 'rxjs';
import { ApiError } from '../../core/api/api-error';
import { AuthService } from '../../core/auth/auth.service';
import { Icon, IconName } from '../../shared/ui/icon/icon';

interface Feature {
  readonly icon: IconName;
  readonly title: string;
  readonly text: string;
}

@Component({
  selector: 'app-login',
  imports: [Icon],
  templateUrl: './login.html',
  styleUrl: './login.scss',
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly features: readonly Feature[] = [
    {
      icon: 'documents',
      title: 'Answers with sources',
      text: 'Every answer shows the manuals and reports it is based on.',
    },
    {
      icon: 'agents',
      title: 'Connected knowledge',
      text: 'See how machines, parts and incidents belong together.',
    },
    {
      icon: 'approval',
      title: 'You stay in control',
      text: 'Maintenance tasks are only saved after your approval.',
    },
  ];
  protected readonly isPasswordVisible = signal(false);
  protected readonly isBusy = signal(false);
  protected readonly error = signal<string | null>(null);

  protected signIn(event: Event, email: string, password: string): void {
    event.preventDefault();
    this.isBusy.set(true);
    this.error.set(null);
    this.auth
      .signIn(email, password)
      .pipe(
        finalize(() => this.isBusy.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        // The router only opens pages of this application, so the address cannot lead elsewhere.
        next: () =>
          void this.router.navigateByUrl(this.route.snapshot.queryParamMap.get('returnUrl') ?? '/'),
        error: (error: ApiError) => this.error.set(error.message),
      });
  }
}
