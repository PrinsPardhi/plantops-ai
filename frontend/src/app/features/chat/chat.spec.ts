import { HttpDownloadProgressEvent, HttpEventType, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { environment } from '../../../environments/environment';
import { Chat } from './chat';
import { ChatEvent } from './chat.model';

const CITATION = {
  number: 1,
  document_id: 'a',
  file_name: 'EL-8 report.pdf',
  location: 'Page 1',
  chunk_index: 0,
  score: 0.8,
  score_type: 'rerank' as const,
  excerpt: 'The coolant filter was clogged.',
};

describe('Chat', () => {
  let fixture: ComponentFixture<Chat>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    // The simulated browser does not implement scrolling.
    Element.prototype.scrollIntoView = vi.fn();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Chat);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    http.expectOne(`${environment.apiBaseUrl}/documents`).flush({ items: [], total: 0 });
  });

  function ask(question: string): TestRequest {
    const textarea = element.querySelector('textarea')!;
    textarea.value = question;
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    element.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    fixture.detectChanges();
    return http.expectOne(`${environment.apiBaseUrl}/chat/stream`);
  }

  function toText(...events: ChatEvent[]): string {
    return events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join('');
  }

  function receive(request: TestRequest, partialText: string): void {
    const progress: HttpDownloadProgressEvent = {
      type: HttpEventType.DownloadProgress,
      loaded: partialText.length,
      partialText,
    };
    request.event(progress);
    fixture.detectChanges();
  }

  const answerText = () => element.querySelector('.answer')?.textContent;

  it('shows the answer while it arrives, then the checked answer with its sources', () => {
    const request = ask('Why did machine EL-8 overheat?');
    expect(request.request.body).toEqual({
      question: 'Why did machine EL-8 overheat?',
      document_ids: [],
      strategy: null,
    });

    const token = toText({ type: 'token', text: 'The filter [9]' });
    receive(request, token);
    expect(answerText()).toBe('The filter [9]');

    const response = {
      answer: 'The filter was clogged [1].',
      grounded: true,
      citations: [CITATION],
    };
    request.flush(token + toText({ type: 'done', response }));
    fixture.detectChanges();

    expect(answerText()).toBe('The filter was clogged 1.');
    expect(element.querySelector('summary')?.textContent).toContain('EL-8 report.pdf');

    element.querySelector<HTMLButtonElement>('.answer button')!.click();
    fixture.detectChanges();
    expect(element.querySelector('details')?.open).toBe(true);
  });

  it('shows an error that arrives during streaming and can ask again', () => {
    const error = { code: 'ai_provider_timeout', message: 'Too slow.', request_id: null };
    ask('Why?').flush(toText({ type: 'error', error }));
    fixture.detectChanges();

    expect(element.querySelector('[role=alert]')?.textContent).toBe('Too slow.');
    element.querySelector<HTMLButtonElement>('app-error-message button')!.click();
    http.expectOne(`${environment.apiBaseUrl}/chat/stream`);
  });

  it('leads to the trace and saves a rating', () => {
    const trace = { type: 'trace', trace_id: 'abc', url: 'http://grafana/abc' } as const;
    const response = { answer: 'Clogged [1].', grounded: true, citations: [CITATION] };
    ask('Why?').flush(toText(trace, { type: 'done', response }));
    fixture.detectChanges();
    const rating = element.querySelector('app-answer-rating')!;
    expect(rating.querySelector('a')?.getAttribute('href')).toBe('http://grafana/abc');

    rating.querySelectorAll('button')[1].click();
    const request = http.expectOne(`${environment.apiBaseUrl}/feedback`);
    expect(request.request.body).toEqual({ trace_id: 'abc', is_helpful: false });
    request.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();

    expect(rating.querySelector('[role=status]')?.textContent).toContain('Thank you.');
  });

  it('shows the trace of a failed answer, but no rating', () => {
    const trace = { type: 'trace', trace_id: 'abc', url: 'http://grafana/abc' } as const;
    const error = { code: 'x', message: 'Too slow.', request_id: null };
    ask('Why?').flush(toText(trace, { type: 'error', error }));
    fixture.detectChanges();

    const rating = element.querySelector('app-answer-rating')!;
    expect(rating.querySelector('a')).not.toBeNull();
    expect(rating.querySelector('button')).toBeNull();
  });

  it('shows the backend message when the request itself is refused', () => {
    const body = JSON.stringify({ error: { code: 'x', message: 'Not today.', request_id: null } });
    ask('Why?').flush(body, { status: 503, statusText: 'Service Unavailable' });
    fixture.detectChanges();

    expect(element.querySelector('[role=alert]')?.textContent).toBe('Not today.');
  });

  it('sends the chosen search method', () => {
    const select = element.querySelector<HTMLSelectElement>('#strategy')!;
    select.value = 'advanced';
    select.dispatchEvent(new Event('change'));

    expect(ask('Why?').request.body).toMatchObject({ strategy: 'advanced' });
  });

  it('never renders HTML from an answer', () => {
    receive(ask('Why?'), toText({ type: 'token', text: '<img src=x>' }));

    expect(element.querySelector('.answer img')).toBeNull();
    expect(answerText()).toBe('<img src=x>');
  });

  it('cancels the request when stopped', () => {
    const request = ask('Why?');
    element.querySelector<HTMLButtonElement>('button.secondary')!.click();
    fixture.detectChanges();

    expect(request.cancelled).toBe(true);
    expect(element.textContent).toContain('This answer is incomplete');
  });
});
