import { Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { PlantDocument } from '../../core/documents/document.model';
import { DocumentService } from '../../core/documents/document.service';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { ExampleList } from '../../shared/ui/example-list/example-list';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { ChatExchange } from './chat-exchange/chat-exchange';
import { RetrievalStrategy } from './chat.model';
import { ChatService } from './chat.service';

interface StrategyOption {
  readonly value: RetrievalStrategy;
  readonly label: string;
  readonly description: string;
}

const STRATEGIES: readonly StrategyOption[] = [
  {
    value: 'dense',
    label: 'Meaning (dense)',
    description: 'Finds text with a similar meaning, even if the words differ.',
  },
  {
    value: 'sparse',
    label: 'Exact words (sparse)',
    description: 'Good for codes, such as machine and part numbers.',
  },
  { value: 'hybrid', label: 'Hybrid', description: 'Combines meaning and exact words.' },
  {
    value: 'hybrid_rerank',
    label: 'Hybrid + reranking',
    description: 'Also sorts the results again with a more precise model.',
  },
  {
    value: 'graph',
    label: 'Hybrid + knowledge graph',
    description: 'For questions that connect facts from several documents.',
  },
  {
    value: 'advanced',
    label: 'Full advanced',
    description: 'Also plans several searches for one question. The slowest method.',
  },
];

@Component({
  selector: 'app-chat',
  imports: [ChatExchange, EmptyState, ExampleList, PageHeader, RouterLink],
  templateUrl: './chat.html',
  styleUrl: './chat.scss',
})
export class Chat {
  protected readonly chat = inject(ChatService);

  /** Null when the list could not be loaded. The chat still works without the filter. */
  private readonly loadedDocuments = toSignal<readonly PlantDocument[] | null>(
    inject(DocumentService)
      .list()
      .pipe(
        map((list) => list.items),
        catchError(() => of(null)),
      ),
  );
  protected readonly readyDocuments = computed(() =>
    (this.loadedDocuments() ?? []).filter((document) => document.status === 'ready'),
  );
  protected readonly hasNoDocuments = computed(
    () => this.loadedDocuments() != null && this.readyDocuments().length === 0,
  );

  protected readonly question = signal('');
  /** An empty string means all documents. */
  protected readonly documentId = signal('');
  protected readonly examples = [
    'Why did machine EL-8 overheat?',
    'Compare the incidents of EL-8 and EL-9 in a table.',
    'Which other machines contain the component that caused incident INC-2026-0140?',
  ];
  protected readonly strategies = STRATEGIES;
  protected readonly strategy = signal<RetrievalStrategy | null>(null);
  protected readonly canSend = computed(
    () => this.question().trim() !== '' && !this.chat.isAnswering(),
  );

  protected send(event: Event): void {
    // Keeps the browser from reloading the page, and Enter from adding a line.
    event.preventDefault();
    if (!this.canSend()) {
      return;
    }
    const documentId = this.documentId();
    this.chat.ask({
      question: this.question().trim(),
      document_ids: documentId ? [documentId] : [],
      strategy: this.strategy(),
    });
    this.question.set('');
  }

  protected sendOnEnter(event: Event): void {
    // Shift+Enter adds a line. While composing, Enter confirms a character, e.g. in Japanese.
    if (event instanceof KeyboardEvent && !event.shiftKey && !event.isComposing) {
      this.send(event);
    }
  }
}
