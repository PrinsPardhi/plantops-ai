import { Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { PlantDocument } from '../../core/documents/document.model';
import { DocumentService } from '../../core/documents/document.service';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { ChatExchange } from './chat-exchange/chat-exchange';
import { ChatService } from './chat.service';

@Component({
  selector: 'app-chat',
  imports: [ChatExchange, EmptyState, PageHeader, RouterLink],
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
