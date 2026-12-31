/**
 * A27 — the terminal's `/` menu in the composer: what opens it, what it draws,
 * what the keyboard does with it, and which of Send's two destinations a draft
 * reaches. What the app's own commands do is in `app-commands.test.tsx`, and what
 * becomes of one sent while a turn runs in `queued-command.test.tsx`.
 */
import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Composer } from '../src/features/chat/Composer';
import { strings } from '../src/strings';
import { claudeAgent, claudeNoShim, codexAgent, commandsFor, piAgent } from '../mock/fixtures';
import type { AgentInfo, Command, Session, SessionState } from '../src/protocol/types';
import { composerField as field } from './composerField';

const baseSession: Session = {
  session_id: 'ses-codex',
  device_id: 'dev-mac',
  agent: 'codex',
  title: 'Typecheck the web app',
  cwd: '/Users/me/dev/remote-control/web',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'gpt-5.4-codex',
  permission_mode: 'on-request',
  effort: 'medium',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

function setup(
  overrides: {
    state?: SessionState;
    agent?: AgentInfo;
    commands?: Command[];
    control?: Session['control'];
  } = {},
) {
  const agent = overrides.agent ?? codexAgent;
  const onSend = vi.fn().mockResolvedValue(undefined);
  const onRunCommand = vi.fn().mockResolvedValue(undefined);
  const onCommandsNeeded = vi.fn();
  render(
    <Composer
      session={{
        ...baseSession,
        agent: agent.agent,
        ...(overrides.state ? { state: overrides.state } : {}),
        ...(overrides.control ? { control: overrides.control } : {}),
      }}
      agent={agent}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled={false}
      commands={overrides.commands ?? commandsFor(agent.agent)}
      onSend={onSend}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
      onCommandsNeeded={onCommandsNeeded}
      onRunCommand={onRunCommand}
    />,
  );
  return { onSend, onRunCommand, onCommandsNeeded, user: userEvent.setup() };
}

const panel = () => screen.queryByRole('listbox', { name: strings.commands.menu });
const namesIn = (rows: HTMLElement[]) => rows.map((row) => row.querySelector('.command-name')?.textContent);
const rowNames = () => namesIn(screen.getAllByRole('option'));

/** What an agent that has them all is offered for a slash, before its own. */
const OWN = ['/model', '/effort', '/fast', '/permissions', '/rename'];

describe('opening the panel', () => {
  it('draws the whole list when `/` is typed, and asks the device again', async () => {
    const { user, onCommandsNeeded } = setup();
    await user.click(field());
    await user.keyboard('/');
    expect(panel()).toBeInTheDocument();
    expect(rowNames()).toEqual([...OWN, ...commandsFor('codex').map((c) => `/${c.name}`)]);
    expect(onCommandsNeeded).toHaveBeenCalledTimes(1);
  });

  it('has the app’s own alone for an agent without the capability', async () => {
    const { user, onCommandsNeeded } = setup({ agent: claudeNoShim, commands: [] });
    expect(claudeNoShim.capabilities).not.toContain('commands');
    await user.click(field());
    await user.keyboard('/');
    // A Claude Code without tiers has no speed to choose.
    expect(rowNames()).toEqual(OWN.filter((name) => name !== '/fast'));
    await user.keyboard('compact');
    expect(panel()).not.toBeInTheDocument();
    // The keystroke still reports itself; the page is what gates on capability.
    expect(onCommandsNeeded).toHaveBeenCalled();
  });

  it('has them too while the answer is empty', async () => {
    const { user } = setup({ commands: [] });
    await user.click(field());
    await user.keyboard('/');
    expect(rowNames()).toEqual(OWN);
  });

  it('stays shut for ordinary text that happens to hold a slash', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('look at src/lib/ws.ts');
    expect(panel()).not.toBeInTheDocument();
  });

  it('closes once the first word is followed by a space', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/review ');
    expect(panel()).not.toBeInTheDocument();
    // …and the argument placeholder takes its place as the field's hint.
    expect(screen.getByRole('note')).toHaveTextContent('instructions');
  });
});

describe('filtering', () => {
  it('narrows by prefix of the name as more letters are typed', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/s');
    expect(rowNames()).toEqual(['/status', '/skills']);
    await user.keyboard('ki');
    expect(rowNames()).toEqual(['/skills']);
  });

  it('closes the panel when nothing matches', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/zz');
    expect(panel()).not.toBeInTheDocument();
  });

  it('sections the list only when the agent has more than one group', async () => {
    const { user } = setup({ agent: piAgent });
    await user.click(field());
    await user.keyboard('/');
    for (const group of ['Built-in', 'Prompts', 'Skills', 'Extensions']) {
      expect(screen.getByRole('group', { name: group })).toBeInTheDocument();
    }
  });

  it('has the app’s own under the product’s name, before those of an agent with one source', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/');
    expect(screen.getAllByRole('group').map((group) => group.getAttribute('aria-label'))).toEqual([
      strings.compose.appCommands,
      'Codex',
    ]);
    const own = screen.getByRole('group', { name: strings.compose.appCommands });
    expect(namesIn(within(own).getAllByRole('option'))).toEqual(OWN);

    // Alone, the agent's need no header.
    await user.keyboard('com');
    expect(rowNames()).toEqual(['/compact']);
    expect(screen.queryAllByRole('group')).toHaveLength(0);
  });

  it('finds a command by another of its names, and writes and sends its own', async () => {
    const { user, onRunCommand } = setup({ agent: claudeAgent, commands: commandsFor('claude') });
    await user.click(field());
    await user.keyboard('/rev');
    expect(rowNames()).toEqual(['/code-review']);
    await user.keyboard('{Tab}');
    expect(field()).toHaveValue('/code-review ');

    await user.clear(field());
    await user.keyboard('/review high');
    expect(screen.getByRole('note')).toHaveTextContent('/code-review');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onRunCommand).toHaveBeenCalledExactlyOnceWith('code-review', 'high');
  });
});

describe('the keyboard', () => {
  const selected = () =>
    screen.getAllByRole('option').find((row) => row.getAttribute('aria-selected') === 'true');

  it('starts on the first row and moves with the arrows', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/');
    expect(selected()).toHaveTextContent('/model');
    await user.keyboard('{ArrowDown}');
    expect(selected()).toHaveTextContent('/effort');
    await user.keyboard('{ArrowUp}');
    expect(selected()).toHaveTextContent('/model');
    // The highlight wraps, so the last row is one press away from the first.
    await user.keyboard('{ArrowUp}');
    expect(selected()).toHaveTextContent('/mcp');
  });

  it('names the highlighted row as the field’s active descendant', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/');
    expect(field()).toHaveAttribute('aria-activedescendant', selected()?.id);
  });

  it('takes the highlighted row with Tab, leaving a space for the argument', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/rev{Tab}');
    expect(field()).toHaveValue('/review ');
  });

  it('takes the row with Enter and runs it with the second Enter', async () => {
    const { user, onRunCommand, onSend } = setup();
    await user.click(field());
    await user.keyboard('/comp{Enter}');
    // `compact` takes no argument, so nothing follows the name…
    expect(field()).toHaveValue('/compact');
    expect(onRunCommand).not.toHaveBeenCalled();
    // …and the next Enter is the one that runs it — a moment later, since a
    // plain Enter waits out a possible compositionend before it acts.
    await user.keyboard('{Enter}');
    await waitFor(() => expect(onRunCommand).toHaveBeenCalledWith('compact', undefined));
    expect(onSend).not.toHaveBeenCalled();
  });

  it('closes with Esc and leaves the draft alone', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/comp{Escape}');
    expect(panel()).not.toBeInTheDocument();
    expect(field()).toHaveValue('/comp');
    // Typing brings it back: Esc puts it away, it does not turn it off.
    await user.keyboard('a');
    expect(panel()).toBeInTheDocument();
  });

  it('takes a row with the mouse', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/');
    await user.click(screen.getByRole('option', { name: /\/review/ }));
    expect(field()).toHaveValue('/review ');
  });
});

describe('sending', () => {
  it('runs a listed command instead of sending it as a message', async () => {
    const { user, onRunCommand, onSend } = setup();
    await user.click(field());
    await user.keyboard('/review focus on the retry logic');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onRunCommand).toHaveBeenCalledWith('review', 'focus on the retry logic');
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue('');
  });

  it('sends anything that matches no command as text', async () => {
    const { user, onRunCommand, onSend } = setup();
    await user.click(field());
    await user.keyboard('/nonesuch do the thing');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onSend).toHaveBeenCalledWith('/nonesuch do the thing', [], 'auto');
    expect(onRunCommand).not.toHaveBeenCalled();
  });

  it('reports a refusal under the field and keeps the draft', async () => {
    const { user, onRunCommand } = setup();
    onRunCommand.mockRejectedValueOnce(new Error('wait for the turn to finish'));
    await user.click(field());
    await user.keyboard('/compact');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(await screen.findByRole('alert')).toHaveTextContent('wait for the turn to finish');
    expect(field()).toHaveValue('/compact');
  });
});

describe('while a turn is running', () => {
  /** The same agent on a device from before A85, which refuses a command then. */
  const older: AgentInfo = {
    ...codexAgent,
    capabilities: codexAgent.capabilities.filter((one) => one !== 'queue_commands'),
  };
  const dimmed = () => namesIn(screen.getAllByRole('option').filter((row) => row.classList.contains('dim')));
  /** What stands below the rows. */
  const foot = () => document.querySelector('.command-foot')?.textContent;

  it.each([
    { on: 'a device that holds them', agent: codexAgent, dims: [], says: strings.commands.atTurnEnd },
    {
      on: 'one that cannot',
      agent: older,
      dims: ['/compact', '/review', '/init'],
      says: strings.commands.whileRunning,
    },
  ])('says on $on what becomes of the rows that wait for the turn', async ({ agent, dims, says }) => {
    const { user } = setup({ state: 'running', agent });
    await user.click(field());
    await user.keyboard('/');
    expect(dimmed()).toEqual(dims);
    expect(foot()).toBe(says);

    // Nothing waits among those.
    await user.keyboard('s');
    expect(rowNames()).toEqual(['/status', '/skills']);
    expect(foot()).toBeUndefined();
  });

  it('says nothing of a turn once there is none', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('/');
    expect(dimmed()).toEqual([]);
    expect(foot()).toBeUndefined();
  });

  it('runs one that the device answers itself', async () => {
    const { user, onRunCommand } = setup({ state: 'running' });
    await user.click(field());
    await user.keyboard('/status');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onRunCommand).toHaveBeenCalledExactlyOnceWith('status', undefined);
    expect(field()).toHaveValue('');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('refuses to send one that the device cannot hold, in the footer’s own words', async () => {
    const { user, onRunCommand, onSend } = setup({ state: 'running', agent: older });
    await user.click(field());
    await user.keyboard('/compact');
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onRunCommand).not.toHaveBeenCalled();
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(strings.commands.whileRunning);
    expect(field()).toHaveValue('/compact');
  });
});
