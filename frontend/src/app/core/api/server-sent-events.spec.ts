import { ServerSentEventReader } from './server-sent-events';

describe('ServerSentEventReader', () => {
  it('waits until an event is complete and returns it once', () => {
    const reader = new ServerSentEventReader<{ text: string }>();

    expect(reader.read('data: {"text":"a"}\n\ndata: {"te')).toEqual([{ text: 'a' }]);
    expect(reader.read('data: {"text":"a"}\n\ndata: {"text":"b"}\n\n')).toEqual([{ text: 'b' }]);
    expect(reader.read('data: {"text":"a"}\n\ndata: {"text":"b"}\n\n')).toEqual([]);
  });
});
