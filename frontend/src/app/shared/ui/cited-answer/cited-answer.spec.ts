import { ComponentFixture, TestBed } from '@angular/core/testing';
import { CitedAnswer, CitedSource } from './cited-answer';

const SOURCE: CitedSource = {
  number: 1,
  title: 'report.pdf',
  location: null,
  excerpt: 'text',
  note: null,
};

describe('CitedAnswer', () => {
  let fixture: ComponentFixture<CitedAnswer>;

  function show(answer: string, source = SOURCE, busy = false): HTMLElement {
    fixture = TestBed.createComponent(CitedAnswer);
    fixture.componentRef.setInput('answer', answer);
    fixture.componentRef.setInput('sources', [source]);
    fixture.componentRef.setInput('busy', busy);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const texts = (element: HTMLElement, selector: string) =>
    Array.from(element.querySelectorAll(selector), (item) => item.textContent?.trim());

  it('formats lists, steps and bold text', () => {
    const element = show(
      'The cause was a **clogged filter** [1].\n\n- Pump [1]\n- Valve [7]\n\n2. Stop\n3. Lock',
    );

    expect(texts(element, '.answer p')).toEqual(['The cause was a clogged filter 1.']);
    expect(texts(element, '.answer p strong')).toEqual(['clogged filter']);
    expect(texts(element, '.answer ul li')).toEqual(['Pump 1', 'Valve [7]']);
    expect(texts(element, '.answer ol li')).toEqual(['Stop', 'Lock']);
    expect(element.querySelector('.answer ol')?.getAttribute('start')).toBe('2');
  });

  const TABLE =
    'Downtime:\n| Machine | Hours | Source |\n|---|---|---|\n| EL-8 | 91 | [1] |\n| EL-9 | 36 |\nDone.';

  it('shows a table and draws its numbers', () => {
    const element = show(TABLE);

    expect(texts(element, '.answer td')).toEqual(['EL-8', '91', '1', 'EL-9', '36', '']);
    expect(texts(element, '.answer p')).toEqual(['Downtime:', 'Done.']);
    expect(texts(element, 'app-data-chart .label')).toEqual(['EL-8', 'EL-9']);
  });

  it('draws nothing while the answer is still arriving', () => {
    expect(show(TABLE, SOURCE, true).querySelector('app-data-chart')).toBeNull();
  });

  it('draws the rows of a database source', () => {
    const table = {
      columns: ['machine', 'downtime_hours'],
      rows: [
        ['EL-8', '91'],
        ['EL-9', '36'],
      ],
    };
    const element = show('EL-8 had the most downtime. [1]', { ...SOURCE, table });

    expect(texts(element, 'app-data-chart .value')).toEqual(['91', '36']);
    expect(texts(element, 'details th')).toEqual(['Machine', 'Downtime hours']);
    expect(element.querySelector('blockquote')).toBeNull();
  });

  it('never turns text into HTML or links', () => {
    const element = show('- <img src=x> [link](https://example.com)');

    expect(element.querySelector('.answer img, .answer a')).toBeNull();
    expect(texts(element, '.answer li')).toEqual(['<img src=x> [link](https://example.com)']);
  });
});
