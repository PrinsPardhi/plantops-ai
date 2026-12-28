export type Role = 'viewer' | 'engineer' | 'admin';
export type Permission = 'read' | 'manage_documents' | 'create_tasks' | 'manage_users';

/** Mirrors CurrentUserResponse in backend/app/schemas/user.py. */
export interface CurrentUser {
  readonly id: string;
  readonly email: string;
  readonly role: Role;
  readonly permissions: readonly Permission[];
}

export interface LoginResponse {
  readonly access_token: string;
  readonly user: CurrentUser;
}

export const ROLES: readonly { readonly value: Role; readonly label: string }[] = [
  { value: 'viewer', label: 'Viewer: read and ask' },
  { value: 'engineer', label: 'Engineer: also documents and tasks' },
  { value: 'admin', label: 'Admin: also manage users' },
];

export const MIN_PASSWORD_LENGTH = 12;
