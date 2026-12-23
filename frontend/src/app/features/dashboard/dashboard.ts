import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { HealthService } from '../../core/health/health.service';
import { Icon, IconName } from '../../shared/ui/icon/icon';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { StatusBadge } from '../../shared/ui/status-badge/status-badge';

interface Workspace {
  readonly name: string;
  readonly description: string;
  readonly path: string;
  readonly icon: IconName;
}

@Component({
  selector: 'app-dashboard',
  imports: [Icon, PageHeader, RouterLink, StatusBadge],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.scss',
})
export class Dashboard {
  protected readonly apiStatus = inject(HealthService).status;

  protected readonly workspaces: readonly Workspace[] = [
    {
      name: 'Chat',
      description: 'Ask questions about equipment, procedures and incidents.',
      path: '/chat',
      icon: 'chat',
    },
    {
      name: 'Documents',
      description: 'Manage manuals, procedures and maintenance records.',
      path: '/documents',
      icon: 'documents',
    },
    {
      name: 'Analytics',
      description: 'Review answer quality, usage and system performance.',
      path: '/analytics',
      icon: 'analytics',
    },
  ];
}
