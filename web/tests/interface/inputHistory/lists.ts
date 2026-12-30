/** Which messages of a conversation are inputs, and in which order. */
import type { Trigger } from '../../../src/protocol/types';
import { pastInputs, type PastInput } from '../../../src/stores/inputHistory';

interface Message extends PastInput {
  readonly source: Trigger;
}

interface Question {
  readonly name: string;
  readonly messages: readonly Message[];
  readonly queue: readonly PastInput[];
}

const message = (id: string, text: string, source: Trigger = 'remote'): Message => ({ id, text, source });

export const lists: readonly Question[] = [
  {
    name: "oldest first, whoever of the person's own ways it came by",
    messages: [
      message('m1', 'from the phone'),
      message('m2', 'from the terminal', 'terminal'),
      message('m3', 'was queued', 'queue'),
    ],
    queue: [],
  },
  {
    name: 'nothing an agent or the device wrote',
    messages: [
      message('m1', 'mine'),
      message('m2', "a teammate's report", 'agent'),
      message('m3', 'Continue from where you left off.', 'resume'),
    ],
    queue: [],
  },
  {
    name: 'no message of files alone',
    messages: [message('m1', ''), message('m2', ' \n'), message('m3', 'look at these')],
    queue: [],
  },
  {
    name: 'what waits in the line is the newest',
    messages: [message('m1', 'first')],
    queue: [
      { id: 'q1', text: 'then this' },
      { id: 'q2', text: 'and this' },
    ],
  },
  {
    name: 'a queued message the transcript has already is there once',
    messages: [message('m1', 'first'), message('q1', 'then this', 'queue')],
    queue: [{ id: 'q1', text: 'then this' }],
  },
  { name: 'a command counts', messages: [message('m1', '/compact')], queue: [] },
];

export const inputsAmong = ({ messages, queue }: Question): object => ({
  inputs: pastInputs(messages, queue).map(({ id }) => id),
});
