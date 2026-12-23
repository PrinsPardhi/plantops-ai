import { Component, input } from '@angular/core';

/** Title and short description shown at the top of every page. */
@Component({
  selector: 'app-page-header',
  template: `
    <h1>{{ heading() }}</h1>
    <p>{{ description() }}</p>
  `,
  styles: `
    :host {
      display: block;
      margin-bottom: 24px;
    }
    h1 {
      font-size: 24px;
      font-weight: 600;
      line-height: 1.3;
    }
    p {
      color: var(--color-text-muted);
    }
  `,
})
export class PageHeader {
  readonly heading = input.required<string>();
  readonly description = input.required<string>();
}
