import { Component, inject, input, signal } from '@angular/core';
import { TraceInfo } from '../../../core/quality/quality.model';
import { QualityService } from '../../../core/quality/quality.service';

/** Lets the user rate an answer, and leads to the steps behind it. */
@Component({
  selector: 'app-answer-rating',
  templateUrl: './answer-rating.html',
  styleUrl: './answer-rating.scss',
})
export class AnswerRating {
  private readonly quality = inject(QualityService);

  readonly trace = input.required<TraceInfo>();
  /** A failed answer cannot be rated, but its trace is the most interesting one. */
  readonly canRate = input.required<boolean>();

  protected readonly rating = signal<boolean | null>(null);
  protected readonly hasFailed = signal(false);

  protected rate(isHelpful: boolean): void {
    this.hasFailed.set(false);
    this.quality.rate(this.trace().trace_id, isHelpful).subscribe({
      next: () => this.rating.set(isHelpful),
      error: () => this.hasFailed.set(true),
    });
  }
}
