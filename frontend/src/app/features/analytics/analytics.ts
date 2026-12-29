import { DatePipe, DecimalPipe, PercentPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { ApiError } from '../../core/api/api-error';
import { QualityOverview } from '../../core/quality/quality.model';
import { QualityService } from '../../core/quality/quality.service';
import { ErrorMessage } from '../../shared/ui/error-message/error-message';
import { PageHeader } from '../../shared/ui/page-header/page-header';

/** What the metrics mean, in the order in which they are shown. */
const METRICS: readonly (readonly [string, string, string])[] = [
  ['recall_at_1', 'Recall@1', 'Share of the relevant documents that are in first place'],
  ['recall_at_3', 'Recall@3', 'Share of the relevant documents among the first 3'],
  ['recall_at_5', 'Recall@5', 'Share of the relevant documents among the first 5'],
  ['precision_at_3', 'Precision@3', 'Share of the first 3 places that are relevant'],
  ['mrr', 'MRR', 'How high the first relevant document is. 1 means always first'],
  ['faithfulness', 'Faithfulness', 'Share of sentences that the sources support'],
  ['citation_correctness', 'Citations', 'Share of sentences whose cited source supports them'],
  ['answer_relevance', 'Relevance', 'How well the answer fits the question'],
  ['answer_correctness', 'Correctness', 'Agreement with the expected answer'],
];

@Component({
  selector: 'app-analytics',
  imports: [DatePipe, DecimalPipe, ErrorMessage, PageHeader, PercentPipe],
  templateUrl: './analytics.html',
  styleUrl: './analytics.scss',
})
export class Analytics {
  private readonly quality = inject(QualityService);

  protected readonly overview = signal<QualityOverview | null>(null);
  protected readonly error = signal<string | null>(null);

  protected readonly ratingCount = computed(() => {
    const overview = this.overview();
    return overview ? overview.helpful + overview.not_helpful : 0;
  });
  protected readonly rows = computed(() => {
    const scores = this.overview()?.evaluation?.scores ?? {};
    return METRICS.filter(([key]) => key in scores).map(([key, name, meaning]) => ({
      name,
      meaning,
      value: scores[key],
    }));
  });

  constructor() {
    this.load();
  }

  protected load(): void {
    this.error.set(null);
    this.quality.getOverview().subscribe({
      next: (overview) => this.overview.set(overview),
      error: (error: ApiError) => this.error.set(error.message),
    });
  }
}
