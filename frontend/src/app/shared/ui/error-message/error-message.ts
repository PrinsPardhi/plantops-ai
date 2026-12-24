import { Component, input, output } from '@angular/core';

/** An error with a button to try again. */
@Component({
  selector: 'app-error-message',
  template: `
    <p role="alert">{{ message() }}</p>
    <button type="button" (click)="retry.emit()">Try again</button>
  `,
  styles: `
    :host {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px 16px;
      margin-bottom: 24px;
      padding: 12px 16px;
      border: 1px solid var(--color-error);
      border-radius: var(--radius);
      background: var(--color-surface);
    }
    p {
      color: var(--color-error);
    }
    button {
      padding: 4px 12px;
      border: 1px solid var(--color-border);
      border-radius: var(--radius);
      background: none;
      color: inherit;
      font: inherit;
      cursor: pointer;
    }
  `,
})
export class ErrorMessage {
  readonly message = input.required<string>();
  readonly retry = output();
}
