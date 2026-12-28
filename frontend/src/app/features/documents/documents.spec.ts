import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { signInAs } from '../../core/auth/testing';
import { DocumentStatus, PlantDocument } from '../../core/documents/document.model';
import { Documents } from './documents';

const URL = `${environment.apiBaseUrl}/documents`;

function createDocument(status: DocumentStatus, error: string | null = null): PlantDocument {
  return {
    id: 'a',
    file_name: 'report.pdf',
    file_type: 'pdf',
    size_bytes: 1536,
    version: 1,
    status,
    error_message: error,
    chunk_count: 3,
    graph_status: 'ready',
    graph_error: null,
    graph_fact_count: 7,
    created_at: '2026-08-14T10:00:00Z',
  };
}

describe('Documents', () => {
  let fixture: ComponentFixture<Documents>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    signInAs('engineer');
    fixture = TestBed.createComponent(Documents);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.useRealTimers();
    sessionStorage.clear();
  });

  function respondWith(...items: PlantDocument[]): void {
    http.expectOne({ url: URL, method: 'GET' }).flush({ items, total: items.length });
    fixture.detectChanges();
  }

  const statusText = () => element.querySelector('.status')?.textContent?.trim();

  it('refreshes the status until processing has finished', () => {
    respondWith(createDocument('processing'));
    expect(statusText()).toBe('Processing');

    vi.advanceTimersByTime(2_000);
    respondWith(createDocument('ready'));
    expect(statusText()).toBe('Ready');

    vi.advanceTimersByTime(10_000);
    http.expectNone(URL);
  });

  it('shows why a document failed', () => {
    respondWith(createDocument('failed', 'The file is damaged and cannot be read.'));

    expect(element.querySelector('.reason')?.textContent).toContain('damaged');
  });

  it('processes a failed document again', () => {
    respondWith(createDocument('failed', 'The AI provider is not available right now.'));

    element.querySelector<HTMLButtonElement>('.actions .retry')!.click();
    http.expectOne({ url: `${URL}/a/retry`, method: 'POST' }).flush(createDocument('pending'));
    respondWith(createDocument('ready'));

    expect(statusText()).toBe('Ready');
    expect(element.querySelector('.retry')).toBeNull();
  });

  it('marks old versions', () => {
    respondWith({ ...createDocument('ready'), id: 'b', version: 2 }, createDocument('superseded'));

    const rows = Array.from(element.querySelectorAll('tbody tr'), (row) => row.textContent);
    expect(rows[0]).toContain('Version 2');
    expect(rows[1]).toContain('Old version');
  });

  it('shows why an upload was rejected', () => {
    respondWith();
    const input = element.querySelector<HTMLInputElement>('input[type=file]')!;
    Object.defineProperty(input, 'files', { value: [new File(['x'], 'copy.pdf')] });
    input.dispatchEvent(new Event('change'));
    http
      .expectOne(`${URL}/upload`)
      .flush(
        { error: { code: 'duplicate_document', message: 'Already uploaded.', request_id: null } },
        { status: 409, statusText: 'Conflict' },
      );
    fixture.detectChanges();

    expect(element.querySelector('[role=alert]')?.textContent).toContain('Already uploaded.');
  });

  it('deletes only after a confirmation', () => {
    respondWith(createDocument('ready'));
    element.querySelector<HTMLButtonElement>('.actions button')!.click();
    fixture.detectChanges();
    http.expectNone(`${URL}/a`);

    element.querySelector<HTMLButtonElement>('.actions .danger')!.click();
    http.expectOne({ url: `${URL}/a`, method: 'DELETE' }).flush(null);
    respondWith();

    expect(element.textContent).toContain('No documents yet');
  });

  it('hides upload and delete from users who may only read', () => {
    signInAs('viewer');
    respondWith(createDocument('ready'));

    expect(element.textContent).toContain('report.pdf');
    expect(element.querySelector('app-document-upload')).toBeNull();
    expect(element.querySelector('.actions button')).toBeNull();
  });

  it('offers to try again when the list cannot be loaded', () => {
    http.expectOne(URL).error(new ProgressEvent('error'));
    fixture.detectChanges();
    element.querySelector<HTMLButtonElement>('app-error-message button')!.click();

    respondWith(createDocument('ready'));
    expect(element.querySelector('app-error-message')).toBeNull();
  });
});
