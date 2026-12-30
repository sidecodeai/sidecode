/** A80, A82 — the mock gateway's Claude Code offers and answers what the contract's examples have. */
import { describe, expect, it } from 'vitest';
import { claudeCommands, claudeReports } from '../mock/claudeCommands';
import { commandScript } from '../mock/script';
import type { CommandsResult, Reply } from '../src/protocol/frames';
import type { ToolCallEvent } from '../src/protocol/types';
import { fixturesAvailable, readFixture } from './fixtures';

describe.runIf(fixturesAvailable())('the commands of the mock’s Claude Code', () => {
  it('are those of the example', () => {
    const reply = readFixture<Reply<CommandsResult>>('app/reply.session.commands.claude.json');
    expect(reply.ok && reply.result.commands).toEqual(claudeCommands);
  });

  it.each(Object.keys(claudeReports))('has /%s answered by the device, in a block and without a turn', (name) => {
    const example = readFixture<ToolCallEvent>(`events/tool_call.${name}.json`);
    const events = commandScript('claude', name, undefined, 'req-1').map(({ event }, at) => event(at + 1, 1_000));

    expect(events.map(({ kind }) => kind)).toEqual(['user_message', 'tool_call']);
    expect(events[0]).toMatchObject({ block_id: 'req-1', text: `/${name}`, source: 'remote' });
    const { tool, tool_kind, title, status, output } = example;
    expect(events[1]).toMatchObject({ tool, tool_kind, title, status, output });
    expect(claudeCommands.find((command) => command.name === name)?.anytime).toBe(true);
  });
});
