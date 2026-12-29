import { Component, computed, input } from '@angular/core';

const ICON_PATHS = {
  dashboard: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z',
  chat: 'M4 5h16v11H10l-4 4v-4H4z',
  agents: 'M9 4h6v5H9zM3 15h6v5H3zM15 15h6v5h-6zM12 9v3M6 15v-3h12v3',
  documents: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
  analytics: 'M4 20h16M7 16v-5M12 16V6M17 16v-8',
  settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
  menu: 'M4 7h16M4 12h16M4 17h16',
  logo: 'M12 2.5l8.5 4.8v9.4L12 21.5l-8.5-4.8V7.3zM8 16v-4.5l3 2v-2l3 2v-2l2.5 1.7V16z',
  upload: 'M12 16V4M7 9l5-5 5 5M4 15v5h16v-5',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.5-6 8-6s8 2 8 6',
  approval: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5',
} as const;

export type IconName = keyof typeof ICON_PATHS;

/** Decorative icon. The surrounding link or button must provide the accessible text. */
@Component({
  selector: 'app-icon',
  template: `
    <svg viewBox="0 0 24 24" [attr.width]="size()" [attr.height]="size()" aria-hidden="true">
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
  readonly size = input(20);
  protected readonly path = computed(() => ICON_PATHS[this.name()]);
}
