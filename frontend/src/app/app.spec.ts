import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { App } from './app';
import { routes } from './app.routes';

describe('App', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('shows a navigation link for every page', () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    const links = Array.from(element.querySelectorAll('nav a'), (link) => link.textContent?.trim());
    expect(links).toEqual(['Dashboard', 'Chat', 'Documents', 'Analytics', 'Settings']);
  });

  it.each([
    ['/dashboard', 'Dashboard'],
    ['/chat', 'Chat'],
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
