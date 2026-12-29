import { Component, computed, input, linkedSignal, signal } from '@angular/core';
import { buildChart, findMeasures, LineChart, Measure, TableData } from './chart-data';

/** Size of the drawing. The browser scales it to the available width. */
const WIDTH = 760;
const HEIGHT = 240;
const LEFT = 48;
const RIGHT = 32;
const TOP = 12;
const BOTTOM = 28;
const MAX_TIME_LABELS = 8;

/**
 * Draws the numbers of a table, or nothing if they do not suit a chart.
 *
 * Every value comes from the table, which is always shown near the chart, so nobody has to rely
 * on the drawing alone. Example: <app-data-chart [table]="table" caption="Table: incidents" />
 */
@Component({
  selector: 'app-data-chart',
  templateUrl: './data-chart.html',
  styleUrl: './data-chart.scss',
})
export class DataChart {
  readonly table = input.required<TableData>();
  readonly caption = input('');

  protected readonly measures = computed(() => findMeasures(this.table()));
  protected readonly measure = linkedSignal<Measure | null>(() => this.measures()[0] ?? null);
  protected readonly chart = computed(() => {
    const measure = this.measure();
    return measure && buildChart(this.table(), measure.column);
  });
  protected readonly lines = computed(() => {
    const chart = this.chart();
    return chart?.kind === 'line' ? layOut(chart) : null;
  });

  /** The time under the pointer. Null shows the latest one. */
  private readonly pointedTime = signal<number | null>(null);
  protected readonly time = computed(() => {
    const last = (this.lines()?.times.length ?? 1) - 1;
    return Math.min(this.pointedTime() ?? last, last);
  });

  protected choose(column: string): void {
    this.measure.set(this.measures().find((item) => item.column === Number(column)) ?? null);
  }

  protected point(event: PointerEvent, count: number): void {
    const box = (event.currentTarget as Element).getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * WIDTH;
    const share = (x - LEFT) / (WIDTH - LEFT - RIGHT);
    this.pointedTime.set(Math.max(0, Math.min(count - 1, Math.round(share * (count - 1)))));
  }

  protected leave(): void {
    this.pointedTime.set(null);
  }
}

function layOut(chart: LineChart) {
  const values = chart.series.flatMap((series) => series.values.filter((value) => value !== null));
  const step = getStep(Math.max(...values));
  const top = Math.max(1, Math.ceil(Math.max(...values) / step)) * step;
  const toX = (index: number) => LEFT + (index / (chart.times.length - 1)) * (WIDTH - LEFT - RIGHT);
  const toY = (value: number) => TOP + (1 - value / top) * (HEIGHT - TOP - BOTTOM);
  const isMonthly = chart.times.every((time) => time.length === 7 || time.endsWith('-01'));
  const every = Math.ceil(chart.times.length / MAX_TIME_LABELS);

  return {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    left: LEFT,
    right: WIDTH - RIGHT,
    top: TOP,
    bottom: HEIGHT - BOTTOM,
    unit: chart.unit,
    ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, index) => ({
      // Rounding removes errors such as 0.30000000000000004.
      text: Number((index * step).toPrecision(6)).toLocaleString('en'),
      y: toY(index * step),
    })),
    times: chart.times.map((time, index) => ({
      // Monthly figures are stored with the first day of the month.
      text: isMonthly ? time.slice(0, 7) : time,
      x: toX(index),
      isLabelled: index % every === 0,
    })),
    series: chart.series.map((series) => ({
      name: series.name,
      values: series.values,
      path: toPath(series.values, toX, toY),
      points: series.values.map((value) => (value === null ? null : toY(value))),
    })),
  };
}

/** 1, 2 or 5 times a power of ten, so that about four lines fit. */
function getStep(max: number): number {
  const rough = max / 4 || 1;
  const power = 10 ** Math.floor(Math.log10(rough));
  return ([1, 2, 5].find((factor) => factor * power >= rough) ?? 10) * power;
}

/** A missing value interrupts the line instead of pretending to know it. */
function toPath(
  values: readonly (number | null)[],
  toX: (index: number) => number,
  toY: (value: number) => number,
): string {
  return values
    .map((value, index) => {
      if (value === null) {
        return '';
      }
      const isStart = index === 0 || values[index - 1] === null;
      return `${isStart ? 'M' : 'L'}${toX(index).toFixed(1)} ${toY(value).toFixed(1)}`;
    })
    .join('');
}
