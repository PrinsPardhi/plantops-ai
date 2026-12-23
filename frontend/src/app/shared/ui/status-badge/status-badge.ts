import { Component, computed, input } from '@angular/core';
import { ApiStatus } from '../../../core/health/health.model';

const LABELS: Record<ApiStatus['state'], string> = {
  checking: 'Checking API',
  online: 'API online',
  offline: 'API offline',
};

/** Shows the API state as text plus colour, so it does not rely on colour alone. */
@Component({
  selector: 'app-status-badge',
  template: `<span class="dot"></span>{{ label() }}`,
  host: { '[class]': 'state()' },
  styles: `
    :host {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      color: var(--color-text-muted);
      font-size: 14px;
      font-weight: 600;
      white-space: nowrap;
    }
    :host(.online) {
      color: var(--color-ok);
    }
    :host(.offline) {
      color: var(--color-error);
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: currentColor;
    }
  `,
})
export class StatusBadge {
  readonly state = input.required<ApiStatus['state']>();
  protected readonly label = computed(() => LABELS[this.state()]);
}
