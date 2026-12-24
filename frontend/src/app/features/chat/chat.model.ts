import { ErrorDetail } from '../../core/api/api-error';

/** These types mirror backend/app/schemas/chat.py. */
export interface ChatRequest {
  readonly question: string;
  readonly document_ids: readonly string[];
}

export interface Citation {
  readonly number: number;
  readonly document_id: string;
  readonly file_name: string;
  readonly location: string | null;
  readonly chunk_index: number;
  readonly score: number;
  readonly excerpt: string;
}

export interface ChatResponse {
  readonly answer: string;
  readonly grounded: boolean;
  readonly citations: readonly Citation[];
}

export type ChatEvent =
  | { readonly type: 'token'; readonly text: string }
  | { readonly type: 'done'; readonly response: ChatResponse }
  | { readonly type: 'error'; readonly error: ErrorDetail };

/** One question with its answer, as shown on the page. */
export interface Exchange {
  readonly id: number;
  readonly request: ChatRequest;
  readonly state: 'streaming' | 'done' | 'stopped' | 'failed';
  readonly answer: string;
  readonly citations: readonly Citation[];
  readonly error: string | null;
}
