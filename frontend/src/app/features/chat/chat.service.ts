import { computed, inject, Injectable, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { ApiError } from '../../core/api/api-error';
import { ApiService } from '../../core/api/api.service';
import { ChatEvent, ChatRequest, Exchange } from './chat.model';

/**
 * Holds the conversation, so it survives visiting another page. A browser reload clears it.
 *
 * The backend answers each question on its own and does not know the earlier ones.
 */
@Injectable({ providedIn: 'root' })
export class ChatService {
  private readonly api = inject(ApiService);
  private readonly items = signal<readonly Exchange[]>([]);
  private activeRequest: Subscription | null = null;

  readonly exchanges = this.items.asReadonly();
  readonly isAnswering = computed(() => this.items().some((item) => item.state === 'streaming'));

  ask(request: ChatRequest): void {
    if (this.isAnswering()) {
      return;
    }
    const id = this.items().length;
    this.items.update((items) => [
      ...items,
      { id, request, state: 'streaming', answer: '', citations: [], error: null, trace: null },
    ]);
    this.activeRequest = this.api.postStream<ChatEvent>('/chat/stream', request).subscribe({
      next: (event) => this.apply(id, event),
      error: (error: ApiError) => this.change(id, { state: 'failed', error: error.message }),
      complete: () => this.failIfUnfinished(id),
    });
  }

  /** Cancels the running request and keeps the text received so far. */
  stop(): void {
    this.activeRequest?.unsubscribe();
    const running = this.items().find((item) => item.state === 'streaming');
    if (running) {
      this.change(running.id, { state: 'stopped' });
    }
  }

  private apply(id: number, event: ChatEvent): void {
    switch (event.type) {
      case 'trace':
        this.change(id, { trace: event });
        break;
      case 'token':
        this.change(id, { answer: this.items()[id].answer + event.text });
        break;
      case 'done':
        // Replaces the streamed text, because the backend has now checked the citations.
        this.change(id, {
          state: 'done',
          answer: event.response.answer,
          citations: event.response.citations,
        });
        break;
      case 'error':
        this.change(id, { state: 'failed', error: event.error.message });
        break;
    }
  }

  private failIfUnfinished(id: number): void {
    if (this.items()[id].state === 'streaming') {
      this.change(id, { state: 'failed', error: 'The connection was closed too early.' });
    }
  }

  private change(id: number, changes: Partial<Exchange>): void {
    this.items.update((items) =>
      items.map((item) => (item.id === id ? { ...item, ...changes } : item)),
    );
  }
}
