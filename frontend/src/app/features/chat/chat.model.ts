import { ErrorDetail } from '../../core/api/api-error';
import { TraceEvent, TraceInfo } from '../../core/quality/quality.model';

/** Mirrors RetrievalStrategy in backend/app/config/retrieval.py. */
export type RetrievalStrategy =
  'dense' | 'sparse' | 'hybrid' | 'hybrid_rerank' | 'graph' | 'advanced';

/** These types mirror backend/app/schemas/chat.py. */
export interface ChatRequest {
  readonly question: string;
  readonly document_ids: readonly string[];
  /** Null uses the default of the backend. */
  readonly strategy: RetrievalStrategy | null;
}

export interface Citation {
  readonly number: number;
  readonly document_id: string;
  readonly file_name: string;
  readonly location: string | null;
  readonly chunk_index: number;
  readonly score: number;
  /** Only scores of the same type can be compared. */
  readonly score_type: 'dense' | 'sparse' | 'fusion' | 'graph' | 'rerank';
  readonly excerpt: string;
}

export interface ChatResponse {
  readonly answer: string;
  readonly grounded: boolean;
  readonly citations: readonly Citation[];
}

export type ChatEvent =
  | TraceEvent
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
  /** Null until the backend has accepted the question. */
  readonly trace: TraceInfo | null;
}
