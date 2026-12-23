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
  styles: `
    :host {
      display: grid;
      justify-items: center;
      gap: 8px;
      padding: 64px 24px;
      border: 1px solid var(--color-border);
      border-radius: var(--radius);
      background: var(--color-surface);
      text-align: center;
    }
    app-icon {
      color: var(--color-link);
    }
    h2 {
      font-size: 17px;
      font-weight: 600;
    }
    p {
      max-width: 52ch;
      color: var(--color-text-muted);
    }
  `,
})
export class EmptyState {
  readonly icon = input.required<IconName>();
  readonly heading = input.required<string>();
  readonly message = input.required<string>();
}
