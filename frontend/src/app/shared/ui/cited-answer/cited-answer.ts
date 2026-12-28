import { Component, computed, input } from '@angular/core';

/** The source behind a number such as [1] in an answer. */
export interface CitedSource {
  readonly number: number;
  readonly title: string;
  readonly location: string | null;
  readonly excerpt: string;
  /** Shown below the excerpt. */
  readonly note: string | null;
}

/** A piece of the answer: either plain text or a citation number. */
interface AnswerPart {
  readonly text: string;
  readonly citationNumber: number | null;
}

/** An answer whose numbers open the matching source. Content inside the tag appears between both. */
@Component({
  selector: 'app-cited-answer',
  templateUrl: './cited-answer.html',
  styleUrl: './cited-answer.scss',
})
export class CitedAnswer {
  readonly answer = input.required<string>();
  readonly sources = input.required<readonly CitedSource[]>();
  readonly busy = input(false);

  protected readonly answerParts = computed(() => {
    const knownNumbers = new Set(this.sources().map((source) => source.number));
    // Angular escapes text parts, so an answer can never inject HTML into the page.
    return this.answer()
      .split(/(\[\d+\])/)
      .map((text): AnswerPart => {
        const number = Number(/^\[(\d+)\]$/.exec(text)?.[1]);
        return { text, citationNumber: knownNumbers.has(number) ? number : null };
      });
  });

  protected showSource(number: number, list: HTMLElement): void {
    const details = list.querySelector<HTMLDetailsElement>(`[data-citation="${number}"]`);
    if (details) {
      // Set directly, because the reader can also open and close it without Angular knowing.
      details.open = true;
      details.scrollIntoView({ block: 'nearest' });
    }
  }
}
