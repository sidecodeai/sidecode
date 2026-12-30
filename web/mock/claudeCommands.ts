/**
 * What a Claude Code session offers behind a slash (A80, A82): the lists and the
 * two reports of `protocol/fixtures/app/reply.session.commands.claude.json` and
 * `protocol/fixtures/events/tool_call.status.json` and `tool_call.skills.json`,
 * which `tests/mock-claude-commands.test.ts` holds this to.
 */
import type { Command } from '../src/protocol/types';
import type { Printed } from './script';

export const claudeCommands: Command[] = [
  {
    name: 'compact',
    description: 'Free up context by summarizing the conversation so far',
    argument: 'instructions',
    group: 'Built-in',
  },
  {
    name: 'code-review',
    aliases: ['review'],
    description: 'Review the current diff or a pull request for bugs',
    argument: '[low|medium|high|xhigh|max] [<pr#>|<branch>|<path>]',
    group: 'Built-in',
  },
  {
    name: 'init',
    description: 'Initialize a new CLAUDE.md file with codebase documentation',
    group: 'Built-in',
  },
  {
    name: 'usage',
    aliases: ['cost', 'stats'],
    description: "Show the plan's usage and the session's cost",
    group: 'Built-in',
  },
  {
    name: 'status',
    description: "Show the session's model, settings and context use",
    group: 'Built-in',
    anytime: true,
  },
  {
    name: 'skills',
    description: 'List the skills this session can use',
    group: 'Built-in',
    anytime: true,
  },
  {
    name: 'deep-research',
    description: 'Research a question across many sources',
    argument: 'question',
    group: 'Workflows',
  },
  {
    name: 'release-notes',
    description: 'Draft release notes from the commits since the last tag',
    argument: 'arguments',
    group: 'Skills',
  },
  { name: 'codex:review', description: 'Run a Codex review', argument: 'arguments', group: 'Plugins' },
];

/** What the device answers itself, whatever the agent is doing. */
export const claudeReports: Readonly<Record<string, Printed>> = {
  status: {
    output: [
      'Model: Opus 5.6',
      'Effort: high',
      'Permission mode: Accept edits',
      'Directory: /Users/me/dev/gateway',
      'Branch: main',
      'Context: 18,100 of 400,000 tokens (5%)',
      'Agent: Claude Code 2.1.358',
      'Plan: Max',
      'Session: ad2c9abb-4a1e-470a-835c-228778fc17f0',
    ].join('\n'),
  },
  skills: {
    output: [
      '3 skills',
      '  release-notes [project]: Draft release notes from the commits since the last tag',
      '  pdf-tables [project]: Extract tables from a PDF into CSV',
      '  codex:review [plugin]: Run a Codex review',
    ].join('\n'),
  },
};
