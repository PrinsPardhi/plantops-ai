import { Component, computed, input } from '@angular/core';
import { ApiStatus } from '../../../core/health/health.model';

const LABELS: Record<ApiStatus['state'], string> = {
  checking: 'Checking API',
  online: 'API online',
  offline: 'API offline',
};

/** Shows the API state. The global style "pill" adds the colour. */
@Component({
  selector: 'app-status-badge',
  template: `{{ label() }}`,
  host: { class: 'pill', '[class]': 'state()' },
})
export class StatusBadge {
  readonly state = input.required<ApiStatus['state']>();
  protected readonly label = computed(() => LABELS[this.state()]);
}
