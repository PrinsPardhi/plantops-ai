import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../../environments/environment';
import { ApiService } from './api.service';

describe('ApiService', () => {
  const url = `${environment.apiBaseUrl}/health`;
  let api: ApiService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    api = TestBed.inject(ApiService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('adds the configured base URL', async () => {
    const result = firstValueFrom(api.get('/health'));
    http.expectOne(url).flush({ status: 'ok' });

    await expect(result).resolves.toEqual({ status: 'ok' });
  });

  it('converts the backend error format', async () => {
    const result = firstValueFrom(api.get('/health'));
    const error = { code: 'not_found', message: 'Not Found', request_id: 'abc' };
    http.expectOne(url).flush({ error }, { status: 404, statusText: 'Not Found' });

    await expect(result).rejects.toMatchObject({
      code: 'not_found',
      message: 'Not Found',
      status: 404,
      requestId: 'abc',
    });
  });

  it('reports an unreachable API', async () => {
    const result = firstValueFrom(api.get('/health'));
    http.expectOne(url).error(new ProgressEvent('error'));

    await expect(result).rejects.toMatchObject({ code: 'network_error', status: 0 });
  });
});
