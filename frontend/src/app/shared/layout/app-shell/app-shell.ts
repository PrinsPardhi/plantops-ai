import { Component, signal } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { Header } from '../header/header';
import { Sidebar } from '../sidebar/sidebar';

/** The frame around every page: sidebar, header and the active route. */
@Component({
  selector: 'app-shell',
  imports: [Header, RouterOutlet, Sidebar],
  templateUrl: './app-shell.html',
  styleUrl: './app-shell.scss',
  host: { '(document:keydown.escape)': 'closeMenu()' },
})
export class AppShell {
  /** Only matters on small screens; the sidebar is always visible on large ones. */
  protected readonly menuOpen = signal(false);

  protected toggleMenu(): void {
    this.menuOpen.update((open) => !open);
  }

  protected closeMenu(): void {
    this.menuOpen.set(false);
  }
}
