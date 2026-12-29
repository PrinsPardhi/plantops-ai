import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { AgentAnswer, AgentEvent, AgentName, StepStatus } from './agent.model';
import { Agents } from './agents';

const RUNS = `${environment.apiBaseUrl}/agents/runs`;
const STARTED: AgentEvent = { type: 'started', run_id: 'run-1' };
const DRAFT = { machine: 'EL-8', title: 'Check coolant flow', description: 'Every week' };

const ANSWER: AgentAnswer = {
  answer: 'Both had a clogged filter. [2]',
  grounded: true,
  review_status: 'partial',
  citations: [
    {
      number: 2,
      kind: 'data',
      title: 'Table: incidents',
      location: 'EL-8',
      excerpt: 'a | b',
      table: null,
    },
  ],
  problems: ['graph: It did not respond.'],
};

function step(
  agent: AgentName,
  status: StepStatus,
  message = '',
  sources: string[] = [],
  task_id = '',
  tool: string | null = null,
): AgentEvent {
  return { type: 'step', agent, task_id, tool, status, message, sources };
}

describe('Agents', () => {
  let fixture: ComponentFixture<Agents>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Agents);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  function start(question: string): void {
    const textarea = element.querySelector('textarea')!;
    textarea.value = question;
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    click('button[type=submit]');
  }

  function click(selector: string): void {
    element.querySelector<HTMLButtonElement>(selector)!.click();
    fixture.detectChanges();
  }

  function respond(url: string, ...events: AgentEvent[]): unknown {
    const request = http.expectOne(url);
    request.flush(events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''));
    fixture.detectChanges();
    return request.request.body;
  }

  const progress = () =>
    Array.from(element.querySelectorAll('ol li'), (item) => [
      item.querySelector('.agent')?.textContent,
      item.querySelector('.status')?.textContent,
    ]);

  it('shows the agents, their progress and the answer with its sources', () => {
    start('Compare EL-8 and EL-9');

    const body = respond(
      RUNS,
      STARTED,
      step('supervisor', 'running'),
      { type: 'plan', intent: 'investigation', agents: ['sql', 'graph'] },
      step('supervisor', 'done'),
      step('sql', 'running', 'List the incidents'),
      step('graph', 'running'),
      step('graph', 'retrying', 'Too slow'),
      step('sql', 'done', 'Sources found: 1', ['Table: incidents']),
      step('graph', 'failed', 'It did not respond.'),
      { type: 'done', response: ANSWER },
    );

    expect(body).toEqual({ question: 'Compare EL-8 and EL-9' });
    expect(element.textContent).toContain('Selected: Data agent, Graph agent');
    expect(progress()).toEqual([
      ['Supervisor', 'Done'],
      ['Data agent', 'Done'],
      ['Graph agent', 'Failed'],
    ]);
    expect(element.querySelector('ol')?.textContent).toContain('Table: incidents');
    expect(element.querySelector('.answer')?.textContent).toBe('Both had a clogged filter. 2');
    expect(element.querySelector('details')?.textContent).toContain('Manufacturing data');
    expect(element.textContent).toContain('The reviewer removed statements');
    expect(element.querySelector('.problem')?.textContent).toContain('It did not respond.');
  });

  it('keeps parallel tasks of the same agent apart', () => {
    start('Which SOP?');

    respond(
      RUNS,
      STARTED,
      step('research', 'running', 'First', [], 'a', 'get_maintenance_sop'),
      step('research', 'running', 'Second', [], 'b'),
      step('research', 'done', 'Sources found: 1', ['SOP.md'], 'b'),
      step('research', 'failed', 'Too slow', [], 'a', 'get_maintenance_sop'),
      { type: 'done', response: ANSWER },
    );

    const [first, second] = Array.from(element.querySelectorAll('ol li'), (i) => i.textContent);
    expect(first).toContain('First');
    expect(first).toContain('Tool: get_maintenance_sop');
    expect(first).toContain('Failed');
    expect(second).toContain('SOP.md');
    expect(second).not.toContain('Tool:');
  });

  it.each([
    ['.approval .primary', true],
    ['.approval .secondary', false],
  ])('sends the decision about a proposed task (%s)', (button, approved) => {
    start('Create a task');
    respond(RUNS, STARTED, { type: 'approval', ...DRAFT });
    expect(element.querySelector('.approval')?.textContent).toContain('EL-8: Check coolant flow');

    click(button);
    const body = respond(`${RUNS}/run-1/resume`, { type: 'done', response: ANSWER });

    expect(body).toEqual({ approved });
    expect(element.querySelector('.approval')).toBeNull();
  });

  it('continues a failed run instead of starting again', () => {
    const error = { code: 'x', message: 'The AI provider is down.', request_id: null };
    start('Why?');
    respond(RUNS, STARTED, step('reviewer', 'running'), { type: 'error', error });
    expect(element.querySelector('[role=alert]')?.textContent).toBe('The AI provider is down.');

    click('app-error-message button');
    respond(`${RUNS}/run-1/resume`, step('reviewer', 'running'), step('reviewer', 'done'), {
      type: 'done',
      response: ANSWER,
    });

    expect(progress()).toEqual([['Reviewer', 'Done']]);
    expect(element.querySelector('app-error-message')).toBeNull();
  });

  it('starts again if the first request never arrived', () => {
    start('Why?');
    http.expectOne(RUNS).error(new ProgressEvent('error'));
    fixture.detectChanges();

    click('app-error-message button');

    http.expectOne(RUNS);
  });

  it('can be stopped', () => {
    start('Why?');
    const request = http.expectOne(RUNS);

    click('.controls .secondary');

    expect(request.cancelled).toBe(true);
    expect(element.textContent).toContain('Stopped.');
  });
});
