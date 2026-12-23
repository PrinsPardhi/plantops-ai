import { Component, inject, input, output } from '@angular/core';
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

  protected readonly apiStatus = inject(HealthService).status;
}
