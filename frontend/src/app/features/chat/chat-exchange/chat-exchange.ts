import { Component, computed, input, output } from '@angular/core';
import { AnswerRating } from '../../../shared/ui/answer-rating/answer-rating';
import { CitedAnswer, CitedSource } from '../../../shared/ui/cited-answer/cited-answer';
import { ErrorMessage } from '../../../shared/ui/error-message/error-message';
import { Exchange } from '../chat.model';

/** Shows one question, its answer and the sources behind it. */
@Component({
  selector: 'app-chat-exchange',
  imports: [AnswerRating, CitedAnswer, ErrorMessage],
  templateUrl: './chat-exchange.html',
  styleUrl: './chat-exchange.scss',
})
export class ChatExchange {
  readonly exchange = input.required<Exchange>();
  readonly canRetry = input.required<boolean>();
  readonly retry = output();

  protected readonly sources = computed(() =>
    this.exchange().citations.map((citation): CitedSource => ({
      number: citation.number,
      title: citation.file_name,
      location: citation.location,
      excerpt: citation.excerpt,
      note: `Relevance score (${citation.score_type}): ${citation.score}`,
    })),
  );
}
