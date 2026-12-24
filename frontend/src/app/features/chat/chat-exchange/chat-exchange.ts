import { Component, computed, input, output } from '@angular/core';
import { ErrorMessage } from '../../../shared/ui/error-message/error-message';
import { Exchange } from '../chat.model';

/** A piece of the answer: either plain text or a citation number. */
interface AnswerPart {
  readonly text: string;
  readonly citationNumber: number | null;
}

/** Shows one question, its answer and the sources behind it. */
@Component({
  selector: 'app-chat-exchange',
  imports: [ErrorMessage],
  templateUrl: './chat-exchange.html',
  styleUrl: './chat-exchange.scss',
})
export class ChatExchange {
  readonly exchange = input.required<Exchange>();
  readonly canRetry = input.required<boolean>();
  readonly retry = output();

  protected readonly answerParts = computed(() => {
    const { answer, citations } = this.exchange();
    const knownNumbers = new Set(citations.map((citation) => citation.number));
    // Angular escapes text parts, so an answer can never inject HTML into the page.
    return answer.split(/(\[\d+\])/).map((text): AnswerPart => {
      const number = Number(/^\[(\d+)\]$/.exec(text)?.[1]);
      return { text, citationNumber: knownNumbers.has(number) ? number : null };
    });
  });

  protected showCitation(number: number, sources: HTMLElement): void {
    const details = sources.querySelector<HTMLDetailsElement>(`[data-citation="${number}"]`);
    if (details) {
      // Set directly, because the reader can also open and close it without Angular knowing.
      details.open = true;
      details.scrollIntoView({ block: 'nearest' });
    }
  }
}
