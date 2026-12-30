/**
 * A27 — reading the composer's draft as a slash command, and the list the
 * panel draws from it. What the app's own commands do among the device's is in
 * `interface/app-commands.test.ts`.
 */
import { describe, expect, it } from 'vitest';
import {
  commandQuery,
  commandRows,
  commandSections,
  completionFor,
  destinationOf,
  typedCommand,
  type Offer,
} from '../src/features/chat/commands';
import { commandsFor } from '../mock/fixtures';
import type { Command } from '../src/protocol/types';

const codex = commandsFor('codex');
const pi = commandsFor('pi');

/** The device's commands alone. */
const offer = (commands: Command[]): Offer => ({ can: [], commands });

describe('commandQuery', () => {
  it('opens on the slash alone, with the whole list behind it', () => {
    expect(commandQuery('/')).toBe('');
  });

  it('is the partial name while it is being typed', () => {
    expect(commandQuery('/com')).toBe('com');
    expect(commandQuery('/skill:pdf')).toBe('skill:pdf');
  });

  it('closes the moment the name is followed by anything', () => {
    expect(commandQuery('/review ')).toBeNull();
    expect(commandQuery('/review the diff')).toBeNull();
  });

  it('is null for ordinary text, including a slash inside it', () => {
    expect(commandQuery('')).toBeNull();
    expect(commandQuery('run the tests')).toBeNull();
    expect(commandQuery('look at src/lib/ws.ts')).toBeNull();
    expect(commandQuery('\n/compact')).toBeNull();
  });
});

describe('typedCommand', () => {
  it('splits the first word from the argument', () => {
    expect(typedCommand('/review focus on the retry logic')).toEqual({
      name: 'review',
      argument: 'focus on the retry logic',
    });
  });

  it('leaves the argument out when nothing but space followed', () => {
    expect(typedCommand('/compact')).toEqual({ name: 'compact' });
    expect(typedCommand('/compact   ')).toEqual({ name: 'compact' });
  });
});

describe('destinationOf', () => {
  it('goes to a command only of what the session offers', () => {
    expect(destinationOf('/compact', offer(codex))).toMatchObject({ goes: 'device', command: { name: 'compact' } });
    // A terminal treats an unknown slash as text, and so do we.
    expect(destinationOf('/nonesuch', offer(codex))).toEqual({ goes: 'message' });
    expect(destinationOf('compact', offer(codex))).toEqual({ goes: 'message' });
  });

  it('carries whatever was typed after the name', () => {
    expect(destinationOf('/review gateway/link.py only', offer(codex))).toMatchObject({
      command: { name: 'review' },
      argument: 'gateway/link.py only',
    });
  });

  it('is a message, whatever it says, in a field that is no command’s', () => {
    for (const draft of ['/compact', '/theme', '/model']) {
      expect(destinationOf(draft, null)).toEqual({ goes: 'message' });
    }
  });
});

describe('commandRows', () => {
  const rows = (draft: string, commands: Command[]) =>
    commandRows(draft, offer(commands)).map((c) => c.name);

  it('is a prefix of the name, in the device’s own order', () => {
    expect(rows('/', codex)).toEqual(codex.map((c) => c.name));
    expect(rows('/s', codex)).toEqual(['status', 'skills']);
    expect(rows('/ski', codex)).toEqual(['skills']);
    expect(rows('/zz', codex)).toEqual([]);
  });

  it('matches a namespaced name by its prefix', () => {
    expect(rows('/skill:', pi)).toEqual(['skill:pdf-tables', 'skill:sql-review']);
  });

  it('is nothing in a field that is no command’s', () => {
    expect(commandRows('/', null)).toEqual([]);
  });

  it('waits for the turn where the agent has to be asked', () => {
    const waiting = commandRows('/', { can: ['new', 'model'], commands: codex })
      .filter((row) => row.waitsForTurn)
      .map((row) => row.name);
    expect(waiting).toEqual(['compact', 'review', 'init']);
  });
});

describe('commandSections', () => {
  const headings = (can: Offer['can'], commands: Command[], draft = '/') =>
    commandSections(commandRows(draft, { can, commands }), 'Codex').map((s) => s.heading);

  it('draws no header when the agent distinguishes one group or none', () => {
    expect(headings([], codex)).toEqual([null]);
    expect(headings([], [{ name: 'compact', description: 'x', group: 'Built-in' }])).toEqual([null]);
  });

  it('sections by group, in the order the groups first appear', () => {
    const sections = commandSections(commandRows('/', offer(pi)), 'pi');
    expect(sections.map((s) => s.heading)).toEqual(['Built-in', 'Prompts', 'Skills', 'Extensions']);
    expect(sections.flatMap((s) => s.items)).toHaveLength(pi.length);
  });

  it('has the app’s own first and under the product’s name, alone too', () => {
    expect(headings(['new'], pi)).toEqual(['SideCode', 'Built-in', 'Prompts', 'Skills', 'Extensions']);
    expect(headings(['new'], [])).toEqual(['SideCode']);
  });

  it('has the agent’s name behind them for what says no group', () => {
    expect(headings(['new'], codex)).toEqual(['SideCode', 'Codex']);
    expect(headings(['new'], codex, '/comp')).toEqual([null]);
    // Beside groups of its own too, but only where one of the app's is before it.
    const mixed = [...codex.slice(0, 1), ...pi.slice(0, 1)];
    expect(headings(['new'], mixed)).toEqual(['SideCode', 'Codex', 'Built-in']);
    expect(headings([], mixed)).toEqual([null, 'Built-in']);
  });
});

describe('completionFor', () => {
  it('leaves a space only where an argument goes', () => {
    expect(completionFor({ name: 'compact' })).toBe('/compact');
    expect(completionFor({ name: 'review', argument: 'instructions' })).toBe('/review ');
  });
});
