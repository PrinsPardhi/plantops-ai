import { Component } from '@angular/core';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { PageHeader } from '../../shared/ui/page-header/page-header';

@Component({
  selector: 'app-chat',
  imports: [EmptyState, PageHeader],
  template: `
    <app-page-header heading="Chat" description="Ask questions about your plant documentation." />
    <app-empty-state
      icon="chat"
      heading="Chat is not available yet"
      message="Once documents can be indexed, you will be able to ask questions here and see the sources behind each answer."
    />
  `,
})
export class Chat {}
