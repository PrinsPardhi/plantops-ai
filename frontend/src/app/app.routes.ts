import { Routes } from '@angular/router';

/** loadComponent downloads a page's code only when the user first opens it. */
export const routes: Routes = [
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
];
