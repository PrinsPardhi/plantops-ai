/** These types mirror backend/app/schemas/quality.py and api/server_sent_events.py. */

/** Finds everything that happened for one answer. */
export interface TraceInfo {
  readonly trace_id: string;
  /** Null if no trace tool is configured. */
  readonly url: string | null;
}

export type TraceEvent = { readonly type: 'trace' } & TraceInfo;

export interface Evaluation {
  readonly created_at: string;
  readonly strategy: string;
  readonly question_count: number;
  readonly embedding_model: string;
  /** Null if only the search was measured. */
  readonly answer_model: string | null;
  /** Name of the metric: value from 0 to 1. */
  readonly scores: Readonly<Record<string, number>>;
}

export interface QualityOverview {
  readonly helpful: number;
  readonly not_helpful: number;
  readonly evaluation: Evaluation | null;
}
