import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { ApiService } from '../../../core/api/api.service';
import { Role } from '../../../core/auth/user.model';

/** Mirrors UserResponse in backend/app/schemas/user.py. */
export interface ManagedUser {
  readonly id: string;
  readonly email: string;
  readonly role: Role;
  readonly is_active: boolean;
}

/** Fields that are left out stay unchanged. */
export type UserChanges = Partial<Pick<ManagedUser, 'role' | 'is_active'> & { password: string }>;

@Injectable({ providedIn: 'root' })
export class UserService {
  private readonly api = inject(ApiService);

  list(): Observable<readonly ManagedUser[]> {
    return this.api.get('/users');
  }

  create(email: string, password: string, role: Role): Observable<ManagedUser> {
    return this.api.post('/users', { email, password, role });
  }

  update(id: string, changes: UserChanges): Observable<ManagedUser> {
    return this.api.patch(`/users/${id}`, changes);
  }
}
