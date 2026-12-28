import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { Role } from '../../core/auth/user.model';
import { signInAs } from '../../core/auth/testing';
import { Settings } from './settings';

const USERS = `${environment.apiBaseUrl}/users`;
const OWN = { id: 'admin-id', email: 'admin@example.com', role: 'admin', is_active: true };
const OTHER = { id: 'b', email: 'b@example.com', role: 'viewer', is_active: true };

describe('Settings', () => {
  let fixture: ComponentFixture<Settings>;
  let element: HTMLElement;
  let http: HttpTestingController;

  function open(role: Role): void {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    signInAs(role);
    fixture = TestBed.createComponent(Settings);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  }

  afterEach(() => sessionStorage.clear());

  it('shows user management only to admins', () => {
    open('engineer');

    expect(element.querySelector('app-change-password')).not.toBeNull();
    expect(element.querySelector('app-user-management')).toBeNull();
    http.expectNone(USERS);
  });

  it('blocks another user, but offers no actions for the own account', () => {
    open('admin');
    http.expectOne(USERS).flush([OWN, OTHER]);
    fixture.detectChanges();
    const rows = element.querySelectorAll('tbody tr');
    expect(rows[0].querySelectorAll('button')).toHaveLength(0);
    expect(rows[0].querySelector('select')?.disabled).toBe(true);
    expect(rows[1].querySelector('select')?.value).toBe('viewer');

    element.querySelector<HTMLButtonElement>('[aria-label="Block b@example.com"]')!.click();
    const request = http.expectOne({ url: `${USERS}/b`, method: 'PATCH' });
    expect(request.request.body).toEqual({ is_active: false });
    request.flush({});
    http.expectOne(USERS).flush([OWN, { ...OTHER, is_active: false }]);
    fixture.detectChanges();

    expect(element.querySelectorAll('tbody tr')[1].textContent).toContain('Blocked');
  });

  it('shows why a user could not be added', () => {
    open('admin');
    http.expectOne(USERS).flush([OWN]);
    fixture.detectChanges();

    element.querySelector('form.create')!.dispatchEvent(new Event('submit'));
    const request = http.expectOne({ url: USERS, method: 'POST' });
    expect(request.request.body).toMatchObject({ role: 'viewer' });
    request.flush(
      { error: { code: 'duplicate_user', message: 'Already in use.', request_id: null } },
      { status: 409, statusText: 'Conflict' },
    );
    fixture.detectChanges();

    expect(element.querySelector('[role=alert]')?.textContent).toContain('Already in use.');
  });
});
