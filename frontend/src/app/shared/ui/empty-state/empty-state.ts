import { Component, input } from '@angular/core';
import { Icon, IconName } from '../icon/icon';

/** Explains why an area is empty. */
@Component({
  selector: 'app-empty-state',
  imports: [Icon],
  template: `
    <app-icon [name]="icon()" />
    <h2>{{ heading() }}</h2>
    <p>{{ message() }}</p>
  `,
  host: { class: 'card' },
  styles: `
    :host {
      display: grid;
      align-content: center;
      justify-items: center;
      gap: 8px;
      padding: 56px 24px;
      text-align: center;
    }
    app-icon {
      margin-bottom: 8px;
      padding: 16px;
      border-radius: 50%;
      background: var(--color-link-soft);
      color: var(--color-link);
    }
    h2 {
      font-size: 19px;
    }
    p {
      max-width: 56ch;
      color: var(--color-text-muted);
    }
  `,
})
export class EmptyState {
  readonly icon = input.required<IconName>();
  readonly heading = input.required<string>();
  readonly message = input.required<string>();
}
