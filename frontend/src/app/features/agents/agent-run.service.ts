import { computed, inject, Injectable, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { ApiError } from '../../core/api/api-error';
import { ApiService } from '../../core/api/api.service';
import { AgentEvent, AgentRun, Step } from './agent.model';

const PATH = '/agents/runs';

/** Holds the latest run, so it survives visiting another page. A browser reload clears it. */
@Injectable({ providedIn: 'root' })
export class AgentRunService {
  private readonly api = inject(ApiService);
  private readonly current = signal<AgentRun | null>(null);
  private activeRequest: Subscription | null = null;

  readonly run = this.current.asReadonly();
  readonly isBusy = computed(() => this.run()?.state === 'running');

  start(question: string): void {
    this.current.set({
      id: null,
      question,
      state: 'running',
      agents: [],
      steps: [],
      draft: null,
      answer: null,
      error: null,
    });
    this.listen(PATH, { question });
  }

  /** Answers the question whether a proposed task may be saved. */
  decide(approved: boolean): void {
    this.resume({ approved });
  }

  /** Continues after an error. Finished steps are not repeated. */
  retry(): void {
    const run = this.run();
    if (run?.id) {
      this.resume({});
    } else if (run) {
      this.start(run.question);
    }
  }

  stop(): void {
    this.activeRequest?.unsubscribe();
    this.change({ state: 'stopped' });
  }

  private resume(body: { readonly approved?: boolean }): void {
    this.change({ state: 'running', draft: null, error: null });
    this.listen(`${PATH}/${this.run()?.id}/resume`, body);
  }

  private listen(path: string, body: unknown): void {
    this.activeRequest = this.api.postStream<AgentEvent>(path, body).subscribe({
      next: (event) => this.apply(event),
      error: (error: ApiError) => this.change({ state: 'failed', error: error.message }),
      complete: () => {
        if (this.isBusy()) {
          this.change({ state: 'failed', error: 'The connection was closed too early.' });
        }
      },
    });
  }

  private apply(event: AgentEvent): void {
    switch (event.type) {
      case 'started':
        this.change({ id: event.run_id });
        break;
      case 'plan':
        this.change({ agents: event.agents });
        break;
      case 'step':
        this.change({ steps: updateSteps(this.run()?.steps ?? [], event) });
        break;
      case 'approval':
        this.change({ state: 'waiting', draft: event });
        break;
      case 'done':
        this.change({ state: 'done', answer: event.response });
        break;
      case 'error':
        this.change({ state: 'failed', error: event.error.message });
        break;
    }
  }

  private change(changes: Partial<AgentRun>): void {
    this.current.update((run) => run && { ...run, ...changes });
  }
}

function updateSteps(
  steps: readonly Step[],
  event: Extract<AgentEvent, { type: 'step' }>,
): readonly Step[] {
  const { agent, status, message, sources } = event;
  if (status === 'running') {
    // After an error, the repeated step takes the place of the one that did not finish.
    const finished = steps.filter((step) => step.agent !== agent || !isOpen(step));
    const isParallel = agent === 'research' || agent === 'sql' || agent === 'graph';
    return [
      ...(isParallel ? steps : finished),
      { agent, status, task: message, result: '', sources },
    ];
  }
  const index = steps.findIndex((step) => step.agent === agent && isOpen(step));
  return steps.map((step, position) =>
    position === index ? { ...step, status, result: message, sources } : step,
  );
}

function isOpen(step: Step): boolean {
  return step.status === 'running' || step.status === 'retrying';
}
