import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { routes } from './app.routes';
import { signInAs } from './core/auth/testing';

describe('App', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
    signInAs('admin');
  });

  afterEach(() => sessionStorage.clear());

  it('shows a navigation link for every page', async () => {
    const harness = await RouterTestingHarness.create('/dashboard');

    const links = Array.from(harness.routeNativeElement!.querySelectorAll('nav a'), (link) =>
      link.textContent?.trim(),
    );
    expect(links).toEqual(['Dashboard', 'Chat', 'Agents', 'Documents', 'Analytics', 'Settings']);
  });

  it.each([
    ['/dashboard', 'Dashboard'],
    ['/chat', 'Chat'],
    ['/agents', 'Agents'],
    ['/documents', 'Documents'],
    ['/analytics', 'Analytics'],
    ['/settings', 'Settings'],
    ['/does-not-exist', 'Dashboard'],
  ])('opens %s as the %s page', async (url, heading) => {
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl(url);

    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe(heading);
  });
});
