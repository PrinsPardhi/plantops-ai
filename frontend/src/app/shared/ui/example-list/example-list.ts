import { Component, input, output } from '@angular/core';

/** Questions the user can click instead of typing one. */
@Component({
  selector: 'app-example-list',
  template: `
    <h2>Try an example</h2>
    <ul>
      @for (example of examples(); track example) {
        <li>
          <button type="button" (click)="chosen.emit(example)">{{ example }}</button>
        </li>
      }
    </ul>
  `,
  styles: `
    ul {
      display: grid;
      gap: 8px;
      margin: 12px 0 0;
      padding: 0;
      list-style: none;
    }
    button {
      width: 100%;
      padding: 10px 12px;
      border: 1px solid var(--color-border);
      border-radius: var(--radius);
      background: var(--color-subtle);
      color: inherit;
      font: inherit;
      font-size: 14px;
      text-align: left;
      cursor: pointer;
    }
    button:hover {
      border-color: var(--color-link);
      background: var(--color-link-soft);
    }
  `,
})
export class ExampleList {
  readonly examples = input.required<readonly string[]>();
  readonly chosen = output<string>();
}
