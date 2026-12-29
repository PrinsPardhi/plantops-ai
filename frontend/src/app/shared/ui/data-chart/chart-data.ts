/** A table as plain text. Mirrors TableResponse in backend/app/agents/events.py. */
export interface TableData {
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
}

/** A column with numbers of one unit, which can be drawn. */
export interface Measure {
  readonly column: number;
  readonly label: string;
}

interface Bar {
  readonly label: string;
  /** As written in the table, including the unit. */
  readonly text: string;
  /** Length compared with the longest bar, from 0 to 100. */
  readonly percent: number;
}

export interface BarChart {
  readonly kind: 'bar';
  readonly bars: readonly Bar[];
  /** Rows that did not fit. They are still in the table. */
  readonly hiddenCount: number;
}

interface Series {
  readonly name: string;
  /** One value for each time. Null if the table has none. */
  readonly values: readonly (number | null)[];
}

export interface LineChart {
  readonly kind: 'line';
  readonly times: readonly string[];
  readonly series: readonly Series[];
  readonly unit: string;
}

export type Chart = BarChart | LineChart;

const MAX_BARS = 12;
/** More lines cannot be told apart. The table is better then. */
const MAX_SERIES = 4;
const MIN_TIMES = 3;

const NUMBER = /^(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%|[a-z°µ/]{1,10})?$/i;
/** Codes such as 0140 are names, not amounts. */
const CODE = /^0\d/;
const MISSING = /^(|-|–|—|\?|unknown|n\/a|none|null)$/i;
const TIME = /^\d{4}-\d{2}(-\d{2})?$/;
/** 12 August 2026, or June 2026 */
const WRITTEN_TIME = /^(?:(\d{1,2})\.? )?([a-z]{3,9})\.? (\d{4})$/i;
const MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split(' ');
/** Numbers that only count or name the rows. */
const ORDINAL = /^(#|no\.?|nr\.?|number|rank|step|pos\.?|position|id|page|year|version)$/i;

/** "downtime_hours" becomes "Downtime hours". */
export function toLabel(column: string): string {
  const text = column.replaceAll('_', ' ').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The columns that make a sensible chart. Empty if a table is the better picture. */
export function findMeasures(table: TableData): readonly Measure[] {
  return table.columns
    .map((name, column) => ({ column, label: toLabel(name) }))
    .filter(({ column }) => isMeasure(table, column) && buildChart(table, column) !== null);
}

export function buildChart(table: TableData, measure: number): Chart | null {
  const columns = table.columns.map((_, index) => index).filter((i) => !isMeasure(table, i));
  const time = columns.find((column) =>
    getCells(table, column).every((cell) => toTime(cell) !== null),
  );
  const names = columns.filter((column) => column !== time);
  const uniqueName = names.find((column) => isUnique(getCells(table, column)));
  if (uniqueName !== undefined) {
    return buildBarChart(table, uniqueName, measure);
  }
  if (time === undefined) {
    return null;
  }
  return buildLineChart(table, time, names, measure);
}

function buildBarChart(table: TableData, name: number, measure: number): BarChart | null {
  const rows = table.rows
    .map((row) => ({ label: row[name], text: row[measure], value: parse(row[measure])?.value }))
    .filter((row) => row.value !== undefined) as { label: string; text: string; value: number }[];
  const longest = Math.max(...rows.map((row) => row.value));
  if (longest <= 0 || rows.some((row) => row.value < 0)) {
    return null;
  }
  return {
    kind: 'bar',
    bars: rows.slice(0, MAX_BARS).map(({ label, text, value }) => ({
      label,
      text,
      percent: (value / longest) * 100,
    })),
    hiddenCount: Math.max(0, rows.length - MAX_BARS),
  };
}

function buildLineChart(
  table: TableData,
  time: number,
  names: readonly number[],
  measure: number,
): LineChart | null {
  const rowTimes = getCells(table, time).map((cell) => toTime(cell) ?? cell);
  const times = [...new Set(rowTimes)].sort();
  const name = isUnique(rowTimes)
    ? null
    : names.find((column) =>
        isUnique(table.rows.map((row, index) => `${rowTimes[index]}|${row[column]}`)),
      );
  if (times.length < MIN_TIMES || name === undefined) {
    return null;
  }
  const seriesNames =
    name === null ? [toLabel(table.columns[measure])] : [...new Set(getCells(table, name))];
  if (seriesNames.length > MAX_SERIES) {
    return null;
  }
  const series = seriesNames.map((seriesName) => ({
    name: seriesName,
    values: times.map((value) => {
      const row = table.rows.find(
        (item, index) => rowTimes[index] === value && (name === null || item[name] === seriesName),
      );
      return (row && parse(row[measure])?.value) ?? null;
    }),
  }));
  const values = getCells(table, measure).map(parse);
  if (values.some((item) => item !== null && item.value < 0)) {
    return null;
  }
  return { kind: 'line', times, series, unit: values.find((item) => item?.unit)?.unit ?? '' };
}

function isMeasure(table: TableData, column: number): boolean {
  if (ORDINAL.test(table.columns[column].trim())) {
    return false;
  }
  const cells = getCells(table, column).filter((cell) => !MISSING.test(cell));
  const values = cells.map(parse);
  // Hours and millimetres in one chart would compare what cannot be compared.
  const units = new Set(values.map((item) => item?.unit));
  return cells.length >= 2 && values.every((item) => item !== null) && units.size === 1;
}

/** Written so that sorting the text also sorts the time, for example 2026-08-12. */
function toTime(cell: string): string | null {
  if (TIME.test(cell)) {
    return cell;
  }
  const [, day, name, year] = WRITTEN_TIME.exec(cell) ?? [];
  const month = MONTHS.indexOf((name ?? '').slice(0, 3).toLowerCase()) + 1;
  if (month === 0) {
    return null;
  }
  const parts = [year, `${month}`.padStart(2, '0'), ...(day ? [day.padStart(2, '0')] : [])];
  return parts.join('-');
}

function parse(cell: string): { readonly value: number; readonly unit: string } | null {
  const match = CODE.test(cell) ? null : NUMBER.exec(cell);
  return match && { value: Number(match[1].replaceAll(',', '')), unit: match[2] ?? '' };
}

function getCells(table: TableData, column: number): readonly string[] {
  return table.rows.map((row) => row[column]);
}

function isUnique(cells: readonly string[]): boolean {
  return cells.every((cell) => cell !== '') && new Set(cells).size === cells.length;
}
