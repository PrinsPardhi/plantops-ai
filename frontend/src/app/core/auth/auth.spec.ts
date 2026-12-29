import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { environment } from '../../../environments/environment';
import { routes } from '../../app.routes';
import { authInterceptor } from './auth.interceptor';
import { AuthService } from './auth.service';
import { OPEN_LOGIN_PAGE } from './open-login-page';
import { CurrentUser } from './user.model';

const API = environment.apiBaseUrl;
const USER: CurrentUser = {
  id: 'a',
  email: 'a@example.com',
  role: 'viewer',
  permissions: ['read'],
};

describe('Sign-in', () => {
  const openLoginPage = vi.fn();
  let http: HttpTestingController;

  beforeEach(() => {
    sessionStorage.clear();
    openLoginPage.mockClear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: OPEN_LOGIN_PAGE, useValue: openLoginPage },
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => sessionStorage.clear());

  it('leads visitors to the sign-in page and then to the page they wanted', async () => {
    const harness = await RouterTestingHarness.create('/settings');
    const page = harness.routeNativeElement!;
    expect(TestBed.inject(Router).url).toBe('/login?returnUrl=%2Fsettings');

    page.querySelector<HTMLInputElement>('#email')!.value = USER.email;
    page.querySelector<HTMLInputElement>('#password')!.value = 'my password';
    page.querySelector('form')!.dispatchEvent(new Event('submit'));
    const request = http.expectOne(`${API}/auth/login`);
    expect(request.request.body).toEqual({ email: USER.email, password: 'my password' });
    request.flush({ access_token: 'token-1', user: USER });
    await harness.fixture.whenStable();

    expect(TestBed.inject(Router).url).toBe('/settings');
    expect(sessionStorage.getItem('plantops-token')).toBe('token-1');
  });

  it('shows why signing in failed and stays on the page', async () => {
    const harness = await RouterTestingHarness.create('/login');
    harness.routeNativeElement!.querySelector('form')!.dispatchEvent(new Event('submit'));
    http
      .expectOne(`${API}/auth/login`)
      .flush(
        { error: { code: 'login_failed', message: 'Wrong password.', request_id: null } },
        { status: 401, statusText: 'Unauthorized' },
      );
    harness.detectChanges();

    expect(harness.routeNativeElement?.querySelector('[role=alert]')?.textContent).toContain(
      'Wrong password.',
    );
    expect(openLoginPage).not.toHaveBeenCalled();
  });

  it('can show the typed password', async () => {
    const harness = await RouterTestingHarness.create('/login');
    const page = harness.routeNativeElement!;

    page.querySelector<HTMLButtonElement>('[aria-label="Show password"]')!.click();
    harness.detectChanges();

    expect(page.querySelector<HTMLInputElement>('#password')!.type).toBe('text');
  });

  it('restores the user after a reload', () => {
    sessionStorage.setItem('plantops-token', 'token-1');
    const auth = TestBed.inject(AuthService);
    let result: boolean | undefined;
    auth.restore().subscribe((value) => (result = value));

    const request = http.expectOne(`${API}/auth/me`);
    expect(request.request.headers.get('Authorization')).toBe('Bearer token-1');
    request.flush(USER);

    expect(result).toBe(true);
    expect(auth.user()).toEqual(USER);
    expect(auth.canManageDocuments()).toBe(false);
  });

  it('signs out when the token has expired', () => {
    sessionStorage.setItem('plantops-token', 'old');
    TestBed.inject(HttpClient)
      .get(`${API}/documents`)
      .subscribe({ error: () => undefined });

    http.expectOne(`${API}/documents`).flush(null, { status: 401, statusText: 'Unauthorized' });

    expect(sessionStorage.getItem('plantops-token')).toBeNull();
    expect(openLoginPage).toHaveBeenCalledWith('/');
  });

  it('never sends the token to another server', () => {
    sessionStorage.setItem('plantops-token', 'secret');
    TestBed.inject(HttpClient).get('https://example.com/data').subscribe();

    const { request } = http.expectOne('https://example.com/data');
    expect(request.headers.has('Authorization')).toBe(false);
  });
});
