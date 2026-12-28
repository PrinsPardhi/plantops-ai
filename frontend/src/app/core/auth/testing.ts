import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { AuthService } from './auth.service';
import { Permission, Role } from './user.model';

const PERMISSIONS: Record<Role, readonly Permission[]> = {
  viewer: ['read'],
  engineer: ['read', 'manage_documents', 'create_tasks'],
  admin: ['read', 'manage_documents', 'create_tasks', 'manage_users'],
};

/** Only for tests: signs in through the real service with a fake response. */
export function signInAs(role: Role): void {
  TestBed.inject(AuthService).signIn('', '').subscribe();
  TestBed.inject(HttpTestingController)
    .expectOne(`${environment.apiBaseUrl}/auth/login`)
    .flush({
      access_token: 'test-token',
      user: {
        id: `${role}-id`,
        email: `${role}@example.com`,
        role,
        permissions: PERMISSIONS[role],
      },
    });
}
