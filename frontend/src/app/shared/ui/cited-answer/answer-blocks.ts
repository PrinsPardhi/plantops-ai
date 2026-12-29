import { TableData } from '../data-chart/chart-data';

/** A piece of a line: plain text, bold text or the number of a source. */
export interface AnswerPart {
  readonly text: string;
  readonly isStrong: boolean;
  readonly citationNumber: number | null;
}

type Line = readonly AnswerPart[];

export type AnswerBlock =
  | { readonly kind: 'paragraph' | 'heading'; readonly parts: Line }
  | { readonly kind: 'bullets'; readonly items: readonly Line[] }
  | { readonly kind: 'steps'; readonly start: number; readonly items: readonly Line[] }
  | {
      readonly kind: 'table';
      readonly columns: readonly Line[];
      readonly rows: readonly (readonly Line[])[];
      /** The same table as plain text, for the chart. */
      readonly data: TableData;
    };

const HEADING = /^#{1,6}\s+(.*)$/;
const BULLET = /^\s*[-*•]\s+(.*)$/;
const STEP = /^\s*(\d+)[.)]\s+(.*)$/;
/** The line below the headings of a table, such as |---|:--:| */
const TABLE_RULE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

/**
 * Reads the small part of Markdown that the model may use (see backend/app/rag/prompt.py).
 *
 * The result only contains text, which Angular escapes. An answer can therefore never bring HTML,
 * links or images into the page. Everything unknown stays visible as normal text.
 */
export function parseAnswer(answer: string, knownNumbers: ReadonlySet<number>): AnswerBlock[] {
  const lines = answer.split('\n');
  const blocks: AnswerBlock[] = [];
  const toLine = (text: string) => parseLine(text, knownNumbers);

  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    const step = STEP.exec(line);
    const bullet = BULLET.exec(line);
    const heading = HEADING.exec(line);
    const last = blocks.at(-1);

    if (line.trim() === '') {
      continue;
    }
    if (line.includes('|') && TABLE_RULE.test(lines[index + 1] ?? '')) {
      const end = lines.findIndex((item, position) => position > index && !item.includes('|'));
      const rows = lines.slice(index + 2, end === -1 ? undefined : end);
      blocks.push(parseTable(line, rows, toLine));
      index += rows.length + 1;
    } else if (step) {
      if (last?.kind === 'steps') {
        blocks[blocks.length - 1] = { ...last, items: [...last.items, toLine(step[2])] };
      } else {
        blocks.push({ kind: 'steps', start: Number(step[1]), items: [toLine(step[2])] });
      }
    } else if (bullet) {
      if (last?.kind === 'bullets') {
        blocks[blocks.length - 1] = { ...last, items: [...last.items, toLine(bullet[1])] };
      } else {
        blocks.push({ kind: 'bullets', items: [toLine(bullet[1])] });
      }
    } else {
      blocks.push({
        kind: heading ? 'heading' : 'paragraph',
        parts: toLine(heading?.[1] ?? line),
      });
    }
  }
  return blocks;
}

function parseTable(
  header: string,
  rows: readonly string[],
  toLine: (text: string) => Line,
): AnswerBlock {
  const columns = splitCells(header);
  // A row that is too short or too long must not move values into another column.
  const cells = rows.map((row) => {
    const values = splitCells(row);
    return columns.map((_, index) => values[index] ?? '');
  });
  return {
    kind: 'table',
    columns: columns.map(toLine),
    rows: cells.map((row) => row.map(toLine)),
    data: { columns: columns.map(toPlainText), rows: cells.map((row) => row.map(toPlainText)) },
  };
}

function splitCells(line: string): readonly string[] {
  return line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => cell.trim());
}

function toPlainText(cell: string): string {
  return cell.replace(/\[\d+\]|\*\*|`/g, '').trim();
}

function parseLine(text: string, knownNumbers: ReadonlySet<number>): Line {
  // With one group in the pattern, every second element is the bold text between two **.
  return text.split(/\*\*(.+?)\*\*/).flatMap((section, index) =>
    section
      .split(/(\[\d+\])/)
      .filter((part) => part !== '')
      .map((part): AnswerPart => {
        const number = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
        return {
          text: part.replaceAll('`', ''),
          isStrong: index % 2 === 1,
          citationNumber: knownNumbers.has(number) ? number : null,
        };
      }),
  );
}
