import { Component } from '@angular/core';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { PageHeader } from '../../shared/ui/page-header/page-header';

@Component({
  selector: 'app-analytics',
  imports: [EmptyState, PageHeader],
  template: `
    <app-page-header
      heading="Analytics"
      description="Review answer quality, usage and system performance."
    />
    <app-empty-state
      icon="analytics"
      heading="Analytics are not available yet"
      message="Measurements will appear here once the system starts answering questions."
    />
  `,
})
export class Analytics {}
