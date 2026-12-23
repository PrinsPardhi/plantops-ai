import { Component } from '@angular/core';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { PageHeader } from '../../shared/ui/page-header/page-header';

@Component({
  selector: 'app-documents',
  imports: [EmptyState, PageHeader],
  template: `
    <app-page-header
      heading="Documents"
      description="Manage manuals, procedures and maintenance records."
    />
    <app-empty-state
      icon="documents"
      heading="Document management is not available yet"
      message="You will be able to upload documents here and follow their processing status."
    />
  `,
})
export class Documents {}
