import { Routes } from '@angular/router';
import { signedInGuard } from './core/auth/signed-in.guard';
import { AppShell } from './shared/layout/app-shell/app-shell';

/** loadComponent downloads a page's code only when the user first opens it. */
export const routes: Routes = [
  {
    path: 'login',
    title: 'Sign in | PlantOps AI',
    loadComponent: () => import('./features/login/login').then((m) => m.Login),
  },
  {
    // The guard applies to every page inside the shell.
    path: '',
    component: AppShell,
    canActivate: [signedInGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      {
        path: 'dashboard',
        title: 'Dashboard | PlantOps AI',
        loadComponent: () => import('./features/dashboard/dashboard').then((m) => m.Dashboard),
      },
      {
        path: 'chat',
        title: 'Chat | PlantOps AI',
        loadComponent: () => import('./features/chat/chat').then((m) => m.Chat),
      },
      {
        path: 'agents',
        title: 'Agents | PlantOps AI',
        loadComponent: () => import('./features/agents/agents').then((m) => m.Agents),
      },
      {
        path: 'documents',
        title: 'Documents | PlantOps AI',
        loadComponent: () => import('./features/documents/documents').then((m) => m.Documents),
      },
      {
        path: 'analytics',
        title: 'Analytics | PlantOps AI',
        loadComponent: () => import('./features/analytics/analytics').then((m) => m.Analytics),
      },
      {
        path: 'settings',
        title: 'Settings | PlantOps AI',
        loadComponent: () => import('./features/settings/settings').then((m) => m.Settings),
      },
      { path: '**', redirectTo: 'dashboard' },
    ],
  },
];
