/** What a draft that begins with a slash offers, and where it goes. */
import type { AppControl } from '../../../src/features/chat/appCommands';
import { commandRows, commandSend, destinationOf, type Offer } from '../../../src/features/chat/commands';

interface Question {
  readonly name: string;
  readonly can: readonly AppControl[];
  /** The names of the device's commands. */
  readonly device: readonly string[];
  /** Other names of those, by the name. */
  readonly aliases?: Readonly<Record<string, readonly string[]>>;
  readonly draft: string;
}

const ALL: readonly AppControl[] = ['resume', 'new', 'model', 'effort', 'speed', 'permissions', 'rename'];
const DEVICE: readonly string[] = ['compact', 'status', 'skills', 'skill:pdf-tables'];
const ALIASES = { 'code-review': ['review'], usage: ['cost', 'stats'] };

export const lists: readonly Question[] = [
  { name: 'the whole list', can: ALL, device: DEVICE, draft: '/' },
  { name: 'both names that begin so', can: ALL, device: DEVICE, draft: '/re' },
  { name: "the device's alone", can: ALL, device: DEVICE, draft: '/s' },
  { name: 'a device without commands', can: ALL, device: [], draft: '/' },
  { name: 'an app that can do nothing here', can: [], device: DEVICE, draft: '/' },
  { name: 'neither has any', can: [], device: [], draft: '/' },
  { name: 'one of each', can: ['resume', 'new'], device: DEVICE, draft: '/c' },
  {
    name: "the app's stands for the device's of the same name",
    can: ALL,
    device: ['compact', 'clear', 'model'],
    draft: '/',
  },
  {
    name: "the device's stands where the app cannot",
    can: ['resume'],
    device: ['compact', 'clear', 'model'],
    draft: '/',
  },
  { name: 'capitals are read as small letters', can: ALL, device: DEVICE, draft: '/MOD' },
  { name: 'a complete name closes the list', can: ALL, device: DEVICE, draft: '/model ' },
  { name: "a name of the terminal's is not offered", can: ALL, device: DEVICE, draft: '/theme' },
  { name: 'a slash inside a message', can: ALL, device: DEVICE, draft: 'look at /model' },
  { name: 'an empty field', can: ALL, device: DEVICE, draft: '' },
  {
    name: "by another name of the device's",
    can: ALL,
    device: ['compact', 'code-review', 'usage'],
    aliases: ALIASES,
    draft: '/rev',
  },
  {
    name: 'the name it is found by is not shown',
    can: [],
    device: ['compact', 'code-review', 'usage'],
    aliases: ALIASES,
    draft: '/co',
  },
];

export const sends: readonly Question[] = [
  { name: 'opens a control', can: ALL, device: DEVICE, draft: '/model' },
  { name: 'in capitals', can: ALL, device: DEVICE, draft: '/Model' },
  { name: 'words behind a command that takes none', can: ALL, device: DEVICE, draft: '/model opus' },
  { name: 'not possible here', can: ['resume'], device: DEVICE, draft: '/model' },
  { name: 'another name for the same', can: ALL, device: DEVICE, draft: '/clear' },
  { name: "before the device's own", can: ALL, device: ['clear'], draft: '/clear' },
  { name: "the device's where the app cannot", can: [], device: ['clear'], draft: '/clear' },
  { name: 'the list of past sessions', can: ALL, device: DEVICE, draft: '/resume' },
  { name: 'with words to look for', can: ALL, device: DEVICE, draft: '/resume  release notes ' },
  { name: 'with the new name', can: ALL, device: DEVICE, draft: '/rename Fix the tests' },
  { name: "the device's", can: ALL, device: DEVICE, draft: '/compact' },
  { name: 'with its argument', can: ALL, device: DEVICE, draft: '/compact keep the plan' },
  { name: 'a name with a colon', can: ALL, device: DEVICE, draft: '/skill:pdf-tables report.pdf' },
  { name: "only the terminal's", can: ALL, device: DEVICE, draft: '/theme' },
  { name: 'words behind it make it a message', can: ALL, device: DEVICE, draft: '/theme dark' },
  { name: 'the device offers it after all', can: ALL, device: ['theme'], draft: '/theme' },
  { name: 'a name nobody offers', can: ALL, device: DEVICE, draft: '/deploy' },
  { name: 'a path', can: ALL, device: DEVICE, draft: '/usr/bin/env is missing' },
  { name: 'a slash inside a message', can: ALL, device: DEVICE, draft: 'run /compact' },
  { name: 'a slash alone', can: ALL, device: DEVICE, draft: '/' },
  { name: 'a line break behind the name', can: ALL, device: DEVICE, draft: '/compact\nkeep the plan' },
  {
    name: 'not possible here, with words behind it',
    can: [],
    device: DEVICE,
    draft: '/rename Fix the tests',
  },
  {
    name: "another name of the device's",
    can: ALL,
    device: ['compact', 'code-review', 'usage'],
    aliases: ALIASES,
    draft: '/review high',
  },
  {
    name: "the app's before another name of the device's",
    can: ALL,
    device: ['reset'],
    aliases: { reset: ['clear'] },
    draft: '/clear',
  },
  { name: "a panel of the terminal's", can: ALL, device: DEVICE, draft: '/context' },
];

/** A command of the device's that is sent at some moment of a turn. */
interface Sent {
  readonly name: string;
  /** The device answers it itself, at any time. */
  readonly anytime?: boolean;
  readonly running: boolean;
  /** The agent lists `queue_commands`. */
  readonly queues: boolean;
  /** The field holds an entry taken out of the queue. */
  readonly editing?: boolean;
  /** Sent with what stops the turn. */
  readonly interrupts?: boolean;
}

export const turns: readonly Sent[] = [
  { name: 'between turns', running: false, queues: true },
  { name: 'waits its turn', running: true, queues: true },
  { name: 'stops the turn first', running: true, queues: true, interrupts: true },
  { name: 'needs no turn', anytime: true, running: true, queues: true },
  { name: 'an edit goes back to its place', running: true, queues: true, editing: true },
  { name: 'an edit that stops the turn', running: true, queues: true, editing: true, interrupts: true },
  { name: 'an edit that outlived the turn', running: false, queues: true, editing: true },
  { name: 'an edit into one that needs no turn', anytime: true, running: true, queues: true, editing: true },
  { name: 'a device that cannot hold it', running: true, queues: false },
  { name: 'a device that cannot hold it, stopping the turn', running: true, queues: false, interrupts: true },
  { name: 'a device that cannot hold it, at any time', anytime: true, running: true, queues: false },
  { name: 'a device that cannot hold it, between turns', running: false, queues: false },
  { name: 'an edit for a device that cannot hold it', running: true, queues: false, editing: true },
  { name: 'an edit for it between turns', running: false, queues: false, editing: true },
];

export const goesWhen = ({ anytime = false, running, queues, editing = false, interrupts = false }: Sent): object => ({
  goes: commandSend({ waitsForTurn: !anytime }, { running, queues, editing, interrupts }),
});

const offerOf = ({ can, device, aliases = {} }: Question): Offer => ({
  can,
  commands: device.map((name) => ({ name, description: '', aliases: [...(aliases[name] ?? [])] })),
});

export const rowsFor = (question: Question): object => ({
  rows: commandRows(question.draft, offerOf(question)).map(({ name }) => name),
});

export function goesWhere(question: Question): object {
  // What is sent is trimmed first, as every draft is.
  const to = destinationOf(question.draft.trim(), offerOf(question));
  switch (to.goes) {
    case 'app':
      return { goes: to.goes, does: to.does, argument: to.argument };
    case 'device':
      return { goes: to.goes, runs: to.command.name, argument: to.argument };
    default:
      return { goes: to.goes };
  }
}
