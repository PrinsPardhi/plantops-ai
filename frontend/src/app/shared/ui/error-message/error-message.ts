import { Component, input, output } from '@angular/core';

/** An error with a button to try again. */
@Component({
  selector: 'app-error-message',
  template: `
    <p role="alert">{{ message() }}</p>
    <button type="button" class="secondary small" (click)="retry.emit()">Try again</button>
  `,
  styles: `
    :host {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px 16px;
      margin-bottom: 24px;
      padding: 12px 16px;
      border-radius: var(--radius);
      background: var(--color-error-soft);
    }
    p {
      color: var(--color-error);
    }
  `,
})
export class ErrorMessage {
  readonly message = input.required<string>();
  readonly retry = output();
}
