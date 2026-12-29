import { TestBed } from '@angular/core/testing';
import { buildChart, findMeasures, TableData } from './chart-data';
import { DataChart } from './data-chart';

const RANKING: TableData = {
  columns: ['machine', 'downtime_hours'],
  rows: [
    ['EL-8', '91'],
    ['EL-9', '36.4'],
    ['EL-10', 'unknown'],
  ],
};

function toProduction(...machines: string[]): TableData {
  const months = ['2026-06-01', '2026-07-01', '2026-08-01'];
  return {
    columns: ['month', 'machine', 'downtime_hours'],
    rows: machines.flatMap((machine, index) =>
      months.map((month, position) => [month, machine, `${index * 10 + position}`]),
    ),
  };
}

describe('Chart data', () => {
  it('draws one bar for each named row and leaves out missing values', () => {
    expect(findMeasures(RANKING)).toEqual([{ column: 1, label: 'Downtime hours' }]);
    expect(buildChart(RANKING, 1)).toEqual({
      kind: 'bar',
      bars: [
        { label: 'EL-8', text: '91', percent: 100 },
        { label: 'EL-9', text: '36.4', percent: 40 },
      ],
      hiddenCount: 0,
    });
  });

  it('draws one line for each machine over time', () => {
    expect(buildChart(toProduction('EL-8', 'EL-9'), 2)).toEqual({
      kind: 'line',
      times: ['2026-06-01', '2026-07-01', '2026-08-01'],
      series: [
        { name: 'EL-8', values: [0, 1, 2] },
        { name: 'EL-9', values: [10, 11, 12] },
      ],
      unit: '',
    });
  });

  it('sorts written months by time, not by name', () => {
    const table = {
      columns: ['Month', 'OEE'],
      rows: [
        ['June 2026', '84.1%'],
        ['August 2026', '71.5%'],
        ['July 2026', '82.3%'],
      ],
    };

    expect(buildChart(table, 1)).toEqual({
      kind: 'line',
      times: ['2026-06', '2026-07', '2026-08'],
      series: [{ name: 'OEE', values: [84.1, 82.3, 71.5] }],
      unit: '%',
    });
  });

  it.each([
    [
      'too many lines',
      toProduction('1', '2', '3', '4', '5').columns,
      toProduction(...'abcde').rows,
    ],
    [
      'no numbers',
      ['Part', 'Supplier'],
      [
        ['a', 'b'],
        ['c', 'd'],
      ],
    ],
    [
      'different units',
      ['Part', 'Limit'],
      [
        ['Oil', '60 C'],
        ['Gap', '2 mm'],
      ],
    ],
    [
      'codes',
      ['Part', 'Error code'],
      [
        ['a', '0140'],
        ['b', '0152'],
      ],
    ],
    [
      'numbered steps',
      ['Step', 'Action'],
      [
        ['1', 'Stop'],
        ['2', 'Lock'],
      ],
    ],
  ])('shows no chart for %s', (_, columns, rows) => {
    expect(findMeasures({ columns, rows })).toEqual([]);
  });

  it('lets the reader choose between several values', () => {
    const fixture = TestBed.createComponent(DataChart);
    fixture.componentRef.setInput('table', {
      columns: ['Machine', 'Downtime', 'OEE'],
      rows: [
        ['EL-8', '91 h', '62%'],
        ['EL-9', '36 h', '71%'],
      ],
    });
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('.value')?.textContent).toBe('91 h');

    const select = element.querySelector('select')!;
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(element.querySelector('.value')?.textContent).toBe('62%');
  });
});
