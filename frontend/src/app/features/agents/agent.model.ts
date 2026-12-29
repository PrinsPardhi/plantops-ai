import { ErrorDetail } from '../../core/api/api-error';
import { TraceEvent, TraceInfo } from '../../core/quality/quality.model';
import { TableData } from '../../shared/ui/data-chart/chart-data';

/** These types mirror backend/app/agents/events.py. */
export type AgentName =
  'supervisor' | 'research' | 'sql' | 'graph' | 'analysis' | 'reviewer' | 'task_planner';
export type StepStatus = 'running' | 'retrying' | 'done' | 'failed';
export type ReviewStatus = 'none' | 'approved' | 'partial' | 'rejected' | 'needs_more';

export interface AgentSource {
  readonly number: number;
  readonly kind: 'document' | 'data' | 'graph';
  readonly title: string;
  readonly location: string | null;
  readonly excerpt: string;
  /** The rows behind a source with manufacturing data. */
  readonly table: TableData | null;
}

export interface AgentAnswer {
  readonly answer: string;
  readonly grounded: boolean;
  readonly review_status: ReviewStatus;
  readonly citations: readonly AgentSource[];
  readonly problems: readonly string[];
}

export interface TaskDraft {
  readonly machine: string;
  readonly title: string;
  readonly description: string;
}

export type AgentEvent =
  | TraceEvent
  | { readonly type: 'started'; readonly run_id: string }
  | { readonly type: 'plan'; readonly intent: string; readonly agents: readonly AgentName[] }
  | {
      readonly type: 'step';
      readonly agent: AgentName;
      readonly task_id: string;
      readonly tool: string | null;
      readonly status: StepStatus;
      readonly message: string;
      readonly sources: readonly string[];
    }
  | ({ readonly type: 'approval' } & TaskDraft)
  | { readonly type: 'done'; readonly response: AgentAnswer }
  | { readonly type: 'error'; readonly error: ErrorDetail };

/** One piece of work of an agent, as shown on the page. */
export interface Step {
  readonly agent: AgentName;
  /** Tells apart several tasks of the same agent. */
  readonly taskId: string;
  /** Name of the MCP tool that the agent uses. */
  readonly tool: string | null;
  readonly status: StepStatus;
  /** What the agent was asked to do. */
  readonly task: string;
  /** What came out, or why it is trying again. */
  readonly result: string;
  readonly sources: readonly string[];
}

export interface AgentRun {
  /** Null until the backend has accepted the question. */
  readonly id: string | null;
  readonly question: string;
  readonly state: 'running' | 'waiting' | 'done' | 'failed' | 'stopped';
  readonly agents: readonly AgentName[];
  readonly steps: readonly Step[];
  readonly draft: TaskDraft | null;
  readonly answer: AgentAnswer | null;
  readonly error: string | null;
  /** The latest request. A run that was continued has several. */
  readonly trace: TraceInfo | null;
}
