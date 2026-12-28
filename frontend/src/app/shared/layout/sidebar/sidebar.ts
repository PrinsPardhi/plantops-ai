import { Component, output } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { Icon, IconName } from '../../ui/icon/icon';

interface NavigationItem {
  readonly label: string;
  readonly path: string;
  readonly icon: IconName;
}

@Component({
  selector: 'app-sidebar',
  imports: [Icon, RouterLink, RouterLinkActive],
  templateUrl: './sidebar.html',
  styleUrl: './sidebar.scss',
})
export class Sidebar {
  /** Lets the shell close the mobile menu after a link is chosen. */
  readonly navigated = output();

  protected readonly items: readonly NavigationItem[] = [
    { label: 'Dashboard', path: '/dashboard', icon: 'dashboard' },
    { label: 'Chat', path: '/chat', icon: 'chat' },
    { label: 'Agents', path: '/agents', icon: 'agents' },
    { label: 'Documents', path: '/documents', icon: 'documents' },
    { label: 'Analytics', path: '/analytics', icon: 'analytics' },
    { label: 'Settings', path: '/settings', icon: 'settings' },
  ];
}
