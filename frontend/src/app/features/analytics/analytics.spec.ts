import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { QualityOverview } from '../../core/quality/quality.model';
import { Analytics } from './analytics';

const EVALUATION = {
  created_at: '2026-12-29T08:00:00Z',
  strategy: 'hybrid_rerank',
  question_count: 30,
  embedding_model: 'test-model',
  answer_model: null,
  scores: { mrr: 0.944, recall_at_3: 0.972 },
};

describe('Analytics', () => {
  let fixture: ComponentFixture<Analytics>;
  let element: HTMLElement;

  function show(overview: QualityOverview): void {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(Analytics);
    element = fixture.nativeElement as HTMLElement;
    TestBed.inject(HttpTestingController)
      .expectOne(`${environment.apiBaseUrl}/quality`)
      .flush(overview);
    fixture.detectChanges();
  }

  it('shows ratings and measured values', () => {
    show({ helpful: 3, not_helpful: 1, evaluation: EVALUATION });

    expect(element.querySelector('.figure')?.textContent).toBe('75%');
    const rows = Array.from(element.querySelectorAll('tbody tr'), (row) => row.textContent);
    expect(rows.length).toBe(2);
    expect(rows[0]).toContain('0.97');
    expect(element.textContent).toContain('Only the search was measured');
  });

  it('does not show numbers that do not exist', () => {
    show({ helpful: 0, not_helpful: 0, evaluation: null });

    expect(element.querySelector('.figure')).toBeNull();
    expect(element.querySelector('table')).toBeNull();
  });
});
