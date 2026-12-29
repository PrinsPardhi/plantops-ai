import { Component, computed, inject, signal } from '@angular/core';
import { AnswerRating } from '../../shared/ui/answer-rating/answer-rating';
import { CitedAnswer, CitedSource } from '../../shared/ui/cited-answer/cited-answer';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { ErrorMessage } from '../../shared/ui/error-message/error-message';
import { ExampleList } from '../../shared/ui/example-list/example-list';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { AgentRunService } from './agent-run.service';
import { AgentName, AgentSource, ReviewStatus, StepStatus } from './agent.model';

const AGENT_LABELS: Record<AgentName, string> = {
  supervisor: 'Supervisor',
  research: 'Research agent',
  sql: 'Data agent',
  graph: 'Graph agent',
  analysis: 'Analysis agent',
  reviewer: 'Reviewer',
  task_planner: 'Task planner',
};

const TEAM: readonly { readonly name: AgentName; readonly description: string }[] = [
  { name: 'supervisor', description: 'Decides who works on the question.' },
  { name: 'research', description: 'Searches manuals, procedures and reports.' },
  { name: 'sql', description: 'Reads downtime, incidents and production data.' },
  { name: 'graph', description: 'Follows connections between machines and parts.' },
  { name: 'analysis', description: 'Combines the evidence into an answer.' },
  { name: 'reviewer', description: 'Removes statements without evidence.' },
  { name: 'task_planner', description: 'Prepares tasks for your approval.' },
];

const STATUS_LABELS: Record<StepStatus, string> = {
  running: 'Working',
  retrying: 'Trying again',
  done: 'Done',
  failed: 'Failed',
};

const KIND_LABELS: Record<AgentSource['kind'], string> = {
  document: 'Document',
  data: 'Manufacturing data',
  graph: 'Knowledge graph',
};

const REVIEW_LABELS: Partial<Record<ReviewStatus, string>> = {
  approved: 'The reviewer confirmed every statement.',
  partial: 'The reviewer removed statements that the evidence does not support.',
  rejected: 'The reviewer found no statement that the evidence supports.',
};

@Component({
  selector: 'app-agents',
  imports: [AnswerRating, CitedAnswer, EmptyState, ErrorMessage, ExampleList, PageHeader],
  templateUrl: './agents.html',
  styleUrl: './agents.scss',
})
export class Agents {
  protected readonly service = inject(AgentRunService);
  protected readonly agentLabels = AGENT_LABELS;
  protected readonly statusLabels = STATUS_LABELS;
  protected readonly team = TEAM;
  protected readonly examples = [
    'Why did machine EL-8 overheat?',
    'Which machine had the most downtime?',
    'Compare EL-8 and EL-9 maintenance incidents and identify the common failure pattern.',
    'Create a task to check the coolant flow of EL-8 every week.',
  ];

  protected readonly question = signal('');
  protected readonly canSend = computed(
    () => this.question().trim() !== '' && !this.service.isBusy(),
  );
  protected readonly selectedAgents = computed(() =>
    (this.service.run()?.agents ?? []).map((agent) => AGENT_LABELS[agent]).join(', '),
  );
  protected readonly workingAgents = computed(
    () =>
      new Set(
        (this.service.run()?.steps ?? [])
          .filter((step) => step.status === 'running' || step.status === 'retrying')
          .map((step) => step.agent),
      ),
  );
  protected readonly sources = computed(() =>
    (this.service.run()?.answer?.citations ?? []).map((source): CitedSource => ({
      number: source.number,
      title: source.title,
      location: source.location,
      excerpt: source.excerpt,
      table: source.table,
      note: KIND_LABELS[source.kind],
    })),
  );
  protected readonly review = computed(
    () => REVIEW_LABELS[this.service.run()?.answer?.review_status ?? 'none'],
  );

  protected send(event: Event): void {
    event.preventDefault();
    if (this.canSend()) {
      this.service.start(this.question().trim());
    }
  }
}
