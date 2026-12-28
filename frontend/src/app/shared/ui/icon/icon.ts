import { Component, computed, input } from '@angular/core';

const ICON_PATHS = {
  dashboard: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z',
  chat: 'M4 5h16v11H10l-4 4v-4H4z',
  agents: 'M9 4h6v5H9zM3 15h6v5H3zM15 15h6v5h-6zM12 9v3M6 15v-3h12v3',
  documents: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
  analytics: 'M4 20h16M7 16v-5M12 16V6M17 16v-8',
  settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
  menu: 'M4 7h16M4 12h16M4 17h16',
} as const;

export type IconName = keyof typeof ICON_PATHS;

/** Decorative icon. The surrounding link or button must provide the accessible text. */
@Component({
  selector: 'app-icon',
  template: `
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
      <path [attr.d]="path()" fill="none" stroke="currentColor" stroke-width="1.75" />
    </svg>
  `,
  styles: `
    :host,
    svg {
      display: block;
    }
  `,
})
export class Icon {
  readonly name = input.required<IconName>();
  protected readonly path = computed(() => ICON_PATHS[this.name()]);
}
