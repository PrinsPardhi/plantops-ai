import { Component, inject } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { ChangePassword } from './change-password/change-password';
import { UserManagement } from './user-management/user-management';

@Component({
  selector: 'app-settings',
  imports: [ChangePassword, PageHeader, UserManagement],
  template: `
    <app-page-header heading="Settings" description="Your account and the users of your plant." />
    <div [class.with-aside]="auth.canManageUsers()">
      @if (auth.canManageUsers()) {
        <app-user-management />
      }
      <app-change-password />
    </div>
  `,
})
export class Settings {
  protected readonly auth = inject(AuthService);
}
