import { Component } from '@angular/core';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { PageHeader } from '../../shared/ui/page-header/page-header';

@Component({
  selector: 'app-settings',
  imports: [EmptyState, PageHeader],
  template: `
    <app-page-header heading="Settings" description="Configure your workspace." />
    <app-empty-state
      icon="settings"
      heading="Settings are not available yet"
      message="Workspace preferences will appear here once user accounts exist."
    />
  `,
})
export class Settings {}
