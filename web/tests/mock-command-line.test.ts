/** A85 — how the mock gateway's device reads a message that is a command's line, and in which turn it runs. */
import { describe, expect, it } from 'vitest';
import { claudeCommands } from '../mock/claudeCommands';
import { commandLine, commandNow, refusesWords, takenNext } from '../mock/commandLine';
import { antigravityAgent, claudeAgent, claudeNoShim, codexAgent, commandsFor, grokAgent, piAgent } from '../mock/fixtures';
import type { AgentId, Command } from '../src/protocol/types';

const named = (name: string, more: Partial<Command> = {}): Command => ({ name, description: '', ...more });

describe('the line of a command', () => {
  // A name stands before one that a command in front of it is also called.
  const offered = [named('code-review', { aliases: ['Review', 'compact'] }), named('compact')];

  it.each([
    ['/compact', 'compact', undefined],
    ['/Compact keep the plan', 'compact', 'keep the plan'],
    ['/compact\tkeep\nthe plan ', 'compact', 'keep\nthe plan'],
    ['/compact  ', 'compact', undefined],
    ['/review web', 'code-review', 'web'],
  ])('is %j', (text, name, argument) => {
    const line = commandLine(text, offered);
    expect(line?.command.name).toBe(name);
    expect(line?.argument).toBe(argument);
  });

  it.each(['compact', ' /compact', '/ compact', '/', '/compact\nthe plan', '/compact, then', '/nothing', 'run /compact'])(
    'is not %j, which is a message',
    (text) => expect(commandLine(text, offered)).toBeNull(),
  );
});

describe('words behind a command that takes none', () => {
  const refused = (agent: AgentId, text: string) => refusesWords(agent, commandLine(text, commandsFor(agent))!);

  it('are refused where the device knows that it takes none', () => {
    expect(refused('claude', '/compact now')).toBeNull();
    expect(refused('claude', '/status now')).toBe('/status takes no argument');
    expect(refused('codex', '/status now')).toBe('/status takes no argument');
    expect(refused('codex', '/compact now')).toBe('/compact takes no argument');
    expect(refused('codex', '/compact')).toBeNull();
    expect(refused('codex', '/review the tests')).toBeNull();
    const bare = claudeCommands.find(({ argument, anytime }) => argument === undefined && !anytime)!;
    expect(refused('claude', `/${bare.name} now`)).toBe(`/${bare.name} takes no argument`);
  });

  it('go along where it does not', () => {
    expect(refused('grok', '/compact now')).toBeNull();
    expect(refused('pi', '/skill:pdf-tables the report')).toBeNull();
  });

  it('are left out of one of Codex’s that runs now, and of no other', () => {
    const words = (agent: AgentId, name: string) =>
      commandNow(agent, commandsFor(agent).find((one) => one.name === name)!, 'now').argument;
    expect(words('codex', 'compact')).toBeUndefined();
    expect(words('codex', 'review')).toBe('now');
    // This one is refused with them.
    expect(words('codex', 'status')).toBe('now');
    expect(words('grok', 'compact')).toBe('now');
    expect(commandNow('grok', named('compact'), '')).toEqual({ command: named('compact') });
  });
});

describe('what a terminal takes once it is idle', () => {
  const message = { line: null };
  const command = { line: { command: named('compact') } };

  it('is the messages up to the next command, or that command alone', () => {
    expect(takenNext([])).toEqual([[], []]);
    expect(takenNext([message, message])).toEqual([[message, message], []]);
    expect(takenNext([message, message, command, message])).toEqual([[message, message], [command, message]]);
    expect(takenNext([command, command, message])).toEqual([[command], [command, message]]);
  });
});

describe('the agents of the mock', () => {
  it('hold a command until the turn ends wherever they have commands', () => {
    for (const { capabilities } of [claudeAgent, codexAgent, grokAgent, piAgent, antigravityAgent]) {
      expect(capabilities).toEqual(expect.arrayContaining(['commands', 'queue_commands']));
    }
    expect(claudeNoShim.capabilities).not.toContain('commands');
    expect(claudeNoShim.capabilities).not.toContain('queue_commands');
  });

  // It stands for a version from before A51's, whose messages wait in Up next.
  it('have a Claude Code that does not steer', () => {
    expect(claudeAgent.capabilities).not.toContain('steer');
  });
});
