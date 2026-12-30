/**
 * A82 — the slash commands that are the app's own, from the composer's field: the control each opens, and
 * that none of them, nor a terminal's, reaches the agent. Which rows a draft has and where it goes is in
 * `fixtures/interface/app-commands.json`.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import type { ComponentProps } from 'react';
import { claudeAgent, claudeNoShim, codexAgent, commandsFor } from '../mock/fixtures';
import { RequestError } from '../src/lib/ws';
import type { AgentInfo, QuestionEvent, Session } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { useSessions } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { labelled } from './choice';
import { composerField as field } from './composerField';
import { hold, KEY, session as opened, typed } from './inputHistoryChat';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc: rpcMock, getSocket: () => null, setSocket: () => undefined }));

const { Composer } = await import('../src/features/chat/Composer');

const codex: AgentInfo = { ...codexAgent, capabilities: [...codexAgent.capabilities, 'rename'] };
const session: Session = {
  ...opened,
  agent: 'codex',
  model: codex.models[1]!.id,
  permission_mode: codex.permission_modes[1]!.id,
  effort: codex.efforts[1]!.id,
};

const QUESTION = {
  seq: 5,
  ts: 5,
  kind: 'question',
  block_id: 'q',
  request_id: 'req-q',
  status: 'pending',
  questions: [{ id: 'q1', prompt: 'Which branch?', options: [], multi: false, allow_text: true }],
} as unknown as QuestionEvent;

let clock: ReturnType<typeof pressClock>;
let user: UserEvent;
const did = {
  onSend: vi.fn().mockResolvedValue(undefined),
  onRunCommand: vi.fn().mockResolvedValue(undefined),
  onAnswer: vi.fn().mockResolvedValue(undefined),
  onSetOption: vi.fn(),
  onStartLike: vi.fn(),
};

function open(props: Partial<ComponentProps<typeof Composer>> = {}) {
  render(
    <Composer
      session={session}
      agent={codex}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled={false}
      commands={commandsFor('codex')}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
      {...did}
      {...props}
    />,
  );
  field().focus();
}

const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const press = (name: string) => user.click(screen.getByRole('button', { name }));
/** Writes it, puts the list away and sends it. */
async function send(text: string): Promise<void> {
  write(text);
  await press(strings.compose.send);
}
const nothingLeft = () => {
  for (const reached of [did.onSend, did.onRunCommand, did.onAnswer]) expect(reached).not.toHaveBeenCalled();
};

beforeEach(() => {
  vi.clearAllMocks();
  clock = pressClock();
  user = userEvent.setup();
  rpcMock.mockReset();
  rpcMock.mockResolvedValue({ session });
  hold([typed(1, 'fix the flaky test')]);
  useSessions.setState({ sessions: { [KEY]: session } });
});

describe('a command of the app’s own', () => {
  it('opens the list of models, where the keys go on and come back from', async () => {
    open();
    await send('/model');
    const chosen = screen.getByRole('option', { selected: true });
    expect(chosen).toHaveTextContent(codex.models[1]!.label);
    expect(chosen).toHaveFocus();
    expect(field()).toHaveValue('');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('option')).toBeNull();
    expect(field()).toHaveFocus();
    nothingLeft();
  });

  it('goes through the models with the arrow keys, and on to the effort once one is chosen', async () => {
    open();
    const [first, second] = codex.models;
    // A second time as well: the field, which has an input to walk back to, gets none of these keys.
    for (const closes of ['{Escape}', '']) {
      await send('/model');
      await user.keyboard('{ArrowUp}');
      expect(screen.getByRole('option', { name: first!.label })).toHaveFocus();
      await user.keyboard(`{ArrowDown}{ArrowUp}${closes}`);
      expect(field()).toHaveValue('');
    }
    expect(second!.id).toBe(session.model);
    expect(did.onSetOption).not.toHaveBeenCalled();

    await user.keyboard('{Enter}');
    expect(did.onSetOption).toHaveBeenCalledExactlyOnceWith({ model: first!.id });
    expect(screen.getByRole('slider', { name: strings.composer.effort })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(field()).toHaveFocus();
  });

  it('opens the card at the effort', async () => {
    open();
    await send('/effort');
    expect(screen.getByRole('slider', { name: strings.composer.effort })).toHaveFocus();
    nothingLeft();
  });

  it('opens the card at the speed', async () => {
    open();
    await send('/fast');
    expect(screen.getByRole('button', { name: strings.composer.speed(strings.composer.speedStandard) })).toHaveFocus();
    // The Enter that ran it chooses nothing there, however long it is held.
    expect(fireEvent.keyDown(document.activeElement!, { key: 'Enter', repeat: true })).toBe(false);
    expect(did.onSetOption).not.toHaveBeenCalled();
  });

  it('opens the permission modes, and the field has the keys again once one was chosen', async () => {
    open();
    await send('/permissions');
    expect(screen.getByRole('listbox', { name: strings.composer.permissionMode })).toBeInTheDocument();
    expect(screen.getByRole('option', { selected: true })).toHaveFocus();
    await user.keyboard('{Home}{Enter}');
    expect(did.onSetOption).toHaveBeenCalledExactlyOnceWith({ permission_mode: codex.permission_modes[0]!.id });
    expect(field()).toHaveFocus();
  });

  it('opens it by its word as before, with the keys left where they were', async () => {
    open();
    await send('/model');
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: labelled(strings.composer.modelCard) }));
    expect(screen.queryByRole('option')).toBeNull();
    expect(screen.getByRole('slider', { name: strings.composer.effort })).not.toHaveFocus();
  });

  it.each(['/new', '/clear', '/new fix the build'])('goes to the new-session page for %s', async (text) => {
    open();
    await send(text);
    expect(did.onStartLike).toHaveBeenCalledExactlyOnceWith();
    expect(field()).toHaveValue('');
    nothingLeft();
  });

  it('runs while a turn does', async () => {
    open({ session: { ...session, state: 'running' } });
    await send('/permissions');
    expect(screen.getByRole('listbox', { name: strings.composer.permissionMode })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('is run by the second Enter once the first has taken its row', async () => {
    open();
    await user.keyboard('/mod{Enter}');
    expect(field()).toHaveValue('/model');
    await user.keyboard('{Enter}');
    await waitFor(() => expect(screen.getByRole('option', { selected: true })).toHaveFocus());
    expect(field()).toHaveValue('');
  });

  it('leaves the files where they are', async () => {
    const file = { name: 'trace.log', mime: 'text/plain', size: 1, data_base64: 'eA==' };
    useDrafts.getState().addAttachments(KEY, [file]);
    open();
    await send('/model');
    expect(useDrafts.getState().drafts[KEY]).toMatchObject({ text: '', attachments: [file] });
  });

  it('brings back the draft that waits behind a walk, which the same press does not send', async () => {
    hold([typed(1, '/model')]);
    open();
    write('half a thought');
    fireEvent.keyDown(field(), { key: 'ArrowUp' });
    await press(strings.compose.send);
    expect(field()).toHaveValue('half a thought');
    expect(screen.getByRole('option', { selected: true })).toHaveFocus();

    await press(strings.compose.send);
    expect(did.onSend).not.toHaveBeenCalled();
    clock.later();
    await press(strings.compose.send);
    expect(did.onSend).toHaveBeenCalledOnce();
  });
});

describe('/rename', () => {
  it('opens the field that renames', async () => {
    open();
    await send('/rename');
    expect(screen.getByRole('dialog', { name: strings.sessions.renameTitle })).toBeInTheDocument();
    expect(screen.getByLabelText(strings.sessions.renameLabel)).toHaveValue(session.title);
    expect(rpcMock).not.toHaveBeenCalled();
  });

  it('renames at once with a name behind it', async () => {
    open();
    await send('/rename  Fix the tests ');
    expect(rpcMock).toHaveBeenCalledExactlyOnceWith('session.set', { session_id: 'ses-1', title: 'Fix the tests' });
    expect(field()).toHaveValue('');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('asks for nothing where that is its name already', async () => {
    open();
    await send(`/rename ${session.title}`);
    expect(rpcMock).not.toHaveBeenCalled();
    expect(field()).toHaveValue('');
  });

  it('says what a name cannot be, and leaves it', async () => {
    const text = `/rename ${'x'.repeat(61)}`;
    open();
    await send(text);
    expect(screen.getByRole('alert')).toHaveTextContent(strings.sessions.renameTooLong(60));
    expect(rpcMock).not.toHaveBeenCalled();
    expect(field()).toHaveValue(text);
  });

  it('is back in the field with the reason where the device refuses', async () => {
    rpcMock.mockRejectedValue(new RequestError({ code: 'conflict', message: 'busy' }));
    open();
    await send('/rename Fix the tests');
    expect(await screen.findByRole('alert')).toHaveTextContent(strings.sessions.busy);
    expect(field()).toHaveValue('/rename Fix the tests');
  });
});

describe('a command of the terminal’s', () => {
  it('goes nowhere: its words stay, and a line says why', async () => {
    open();
    await send('/theme');
    expect(screen.getByRole('alert')).toHaveTextContent('/theme works only in the terminal.');
    expect(field()).toHaveValue('/theme');
    nothingLeft();
  });

  it('is what one of the app’s is as well, where the session has no control for it', async () => {
    // A Claude Code in a terminal the device cannot type into: its settings are the terminal's.
    open({ session: { ...session, agent: 'claude', control: 'shared' }, agent: claudeNoShim, commands: [] });
    await send('/permissions');
    expect(screen.getByRole('alert')).toHaveTextContent('/permissions works only in the terminal.');
    nothingLeft();
  });

  it('is a message with words behind it', async () => {
    open();
    await send('/theme dark');
    expect(did.onSend).toHaveBeenCalledExactlyOnceWith('/theme dark', [], 'auto');
  });
});

describe('the same words are no command', () => {
  it('in the answer to a question', async () => {
    open({ question: QUESTION });
    write('/model');
    await press(strings.compose.sendAnswer);
    expect(did.onAnswer).toHaveBeenCalledOnce();
    expect(screen.queryByRole('option')).toBeNull();
  });

  it('in a queued message that is edited', async () => {
    act(() => useDrafts.getState().beginEdit(KEY, { ts: 7, text: 'then ship it' }));
    open();
    await send('/theme');
    expect(did.onSend).toHaveBeenCalledExactlyOnceWith('/theme', [], 'queue', 7);
  });
});

it('has no control for what an agent does not offer', async () => {
  open({ session: { ...session, agent: 'claude' }, agent: { ...claudeAgent, efforts: [] } });
  write('/');
  const names = screen.getAllByRole('option').map((row) => row.querySelector('.command-name')?.textContent);
  expect(names).toContain('/model');
  expect(names).not.toContain('/effort');
});
