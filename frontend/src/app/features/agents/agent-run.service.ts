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
      trace: null,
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
    // Steps that did not finish are repeated and reported again.
    const steps = this.run()?.steps.filter((step) => !isOpen(step)) ?? [];
    this.change({ state: 'running', draft: null, error: null, steps });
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
      case 'trace':
        this.change({ trace: event });
        break;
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
  const { agent, task_id: taskId, tool, status, message, sources } = event;
  const isSame = (step: Step) => step.agent === agent && step.taskId === taskId && isOpen(step);
  if (status === 'running') {
    // The backend can repeat a step. It then takes the place of the one that did not finish.
    return [
      ...steps.filter((step) => !isSame(step)),
      { agent, taskId, tool, status, task: message, result: '', sources },
    ];
  }
  return steps.map((step) => (isSame(step) ? { ...step, status, result: message, sources } : step));
}

function isOpen(step: Step): boolean {
  return step.status === 'running' || step.status === 'retrying';
}
