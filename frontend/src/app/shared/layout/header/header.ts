import { Component, inject, input, output } from '@angular/core';
import { AuthService } from '../../../core/auth/auth.service';
import { HealthService } from '../../../core/health/health.service';
import { Icon } from '../../ui/icon/icon';
import { StatusBadge } from '../../ui/status-badge/status-badge';

@Component({
  selector: 'app-header',
  imports: [Icon, StatusBadge],
  templateUrl: './header.html',
  styleUrl: './header.scss',
})
export class Header {
  readonly menuOpen = input.required<boolean>();
  readonly menuToggled = output();

  protected readonly auth = inject(AuthService);
  protected readonly apiStatus = inject(HealthService).status;
}
