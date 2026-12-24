const EVENT_END = '\n\n';
const DATA_PREFIX = 'data: ';

/**
 * Reads events from a response that is still arriving.
 *
 * Angular passes all text received so far each time, and the text can stop in the middle of
 * an event. The reader remembers its position and only returns events that are complete.
 */
export class ServerSentEventReader<T> {
  private position = 0;

  read(textSoFar: string): T[] {
    const events: T[] = [];
    let end = textSoFar.indexOf(EVENT_END, this.position);
    while (end !== -1) {
      const event = textSoFar.slice(this.position, end);
      events.push(JSON.parse(event.slice(DATA_PREFIX.length)) as T);
      this.position = end + EVENT_END.length;
      end = textSoFar.indexOf(EVENT_END, this.position);
    }
    return events;
  }
}
