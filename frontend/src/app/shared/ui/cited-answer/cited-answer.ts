import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { findMeasures, TableData, toLabel } from '../data-chart/chart-data';
import { DataChart } from '../data-chart/data-chart';
import { parseAnswer } from './answer-blocks';

const MAX_SOURCE_CHARTS = 3;

/** The source behind a number such as [1] in an answer. */
export interface CitedSource {
  readonly number: number;
  readonly title: string;
  readonly location: string | null;
  readonly excerpt: string;
  /** Rows of a database. They are shown instead of the excerpt, and as a chart if possible. */
  readonly table?: TableData | null;
  /** Shown below the excerpt. */
  readonly note: string | null;
}

/**
 * An answer whose numbers open the matching source. Lists and tables are formatted, and numbers
 * are drawn. Content inside the tag appears between the answer and its sources.
 */
@Component({
  selector: 'app-cited-answer',
  imports: [DataChart, NgTemplateOutlet],
  templateUrl: './cited-answer.html',
  styleUrl: './cited-answer.scss',
})
export class CitedAnswer {
  readonly answer = input.required<string>();
  readonly sources = input.required<readonly CitedSource[]>();
  readonly busy = input(false);

  protected readonly toLabel = toLabel;
  protected readonly blocks = computed(() =>
    parseAnswer(this.answer(), new Set(this.sources().map((source) => source.number))),
  );
  protected readonly charts = computed(() =>
    this.sources()
      .flatMap(({ table, title, number }) =>
        table && findMeasures(table).length > 0 ? [{ table, caption: title, number }] : [],
      )
      .slice(0, MAX_SOURCE_CHARTS),
  );

  protected showSource(number: number, list: HTMLElement): void {
    const details = list.querySelector<HTMLDetailsElement>(`[data-citation="${number}"]`);
    if (details) {
      // Set directly, because the reader can also open and close it without Angular knowing.
      details.open = true;
      details.scrollIntoView({ block: 'nearest' });
    }
  }
}
