/**
 * What the composer says over its field, inside the glass: one small line for each
 * thing there is to say and nothing at all otherwise. Each notice's own rules are in
 * the suites of what it is about; here is that they share one place and one look, and
 * how the files of a message are listed there.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { Composer } from '../src/features/chat/Composer';
import type { AttachmentDraft } from '../src/features/chat/attachments';
import { initialView } from '../src/features/live/callState';
import { useLive } from '../src/features/live/store';
import { liveStrings } from '../src/features/live/strings';
import { RequestError } from '../src/lib/ws';
import type { Session } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { sessionKey } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { agreedToVoice } from './voiceConsent';

const session: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

const KEY = sessionKey(session.device_id, session.session_id);

const file = (name: string, size: number): AttachmentDraft => ({
  name,
  mime: 'text/plain',
  size,
  data_base64: 'AAAA',
});

function setup(
  overrides: { control?: Session['control']; onSend?: () => Promise<void> } = {},
) {
  render(
    <Composer
      session={{ ...session, control: overrides.control ?? 'remote' }}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      sttEnabled
      question={null}
      onSend={overrides.onSend ?? vi.fn().mockResolvedValue(undefined)}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
  return userEvent.setup();
}

const above = () => document.querySelector<HTMLElement>('.composer-box-above')!;
const notes = () => [...above().querySelectorAll<HTMLElement>('.composer-note')];

afterEach(() => {
  useLive.getState().reset();
});

describe('the lines over the field', () => {
  it('are none while there is nothing to say', () => {
    setup();
    expect(above()).toBeEmptyDOMElement();
  });

  it('say why a message came back, until they are dismissed', async () => {
    const user = setup({
      onSend: () => Promise.reject(new RequestError({ code: 'device_offline', message: '' })),
    });
    await user.type(field(), 'run the tests{Enter}');

    const alert = await within(above()).findByRole('alert');
    expect(alert).toHaveTextContent(strings.errors.deviceOffline);
    await user.click(within(alert).getByRole('button', { name: strings.common.dismiss }));
    expect(above()).toBeEmptyDOMElement();
    expect(field()).toHaveValue('run the tests');
  });

  it('are gone with the next message that is sent', async () => {
    const onSend = vi
      .fn()
      .mockRejectedValueOnce(new RequestError({ code: 'device_offline', message: '' }))
      .mockResolvedValue(undefined);
    const user = setup({ onSend });
    await user.type(field(), 'run the tests{Enter}');
    await within(above()).findByRole('alert');

    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onSend).toHaveBeenCalledTimes(2);
    expect(above()).toBeEmptyDOMElement();
  });

  // The first message of a new session is refused after the page that sent it has gone.
  it('say why the words in the field came back, until that is dismissed', async () => {
    useDrafts.getState().refuse(KEY, {
      text: 'run the tests',
      attachments: [],
      reason: strings.errors.deviceOffline,
    });
    const user = setup();

    expect(field()).toHaveValue('run the tests');
    const alert = within(above()).getByRole('alert');
    expect(alert).toHaveTextContent(strings.errors.deviceOffline);
    await user.click(within(alert).getByRole('button', { name: strings.common.dismiss }));
    expect(above()).toBeEmptyDOMElement();
    expect(field()).toHaveValue('run the tests');
    expect(useDrafts.getState().drafts[KEY]?.refused).toEqual([]);
  });

  it('forget that reason with the next send, and say it once if it comes again', async () => {
    const reason = strings.errors.deviceOffline;
    useDrafts.getState().refuse(KEY, { text: 'run the tests', attachments: [], reason });
    let refuse: (reason: unknown) => void = () => undefined;
    const onSend = vi.fn(() => new Promise<void>((_, reject) => (refuse = reject)));
    const user = setup({ onSend });

    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(above()).toBeEmptyDOMElement();

    refuse(new RequestError({ code: 'device_offline', message: '' }));
    expect(await within(above()).findAllByText(reason)).toHaveLength(1);
  });

  it('say how a terminal’s session is written from here as well, as a plain remark', () => {
    setup({ control: 'terminal' });
    const [hint, ...rest] = notes();
    expect(rest).toEqual([]);
    expect(hint).toHaveAttribute('role', 'note');
    expect(hint).toHaveAttribute('data-tone', 'quiet');
  });

  // A66: the press neither listens nor ends the call by itself.
  it('say that a call has the microphone, with the way to end it', async () => {
    agreedToVoice();
    useLive.setState({ view: { ...initialView, phase: 'live' } });
    const user = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    const alert = within(above()).getByRole('alert');
    expect(alert).toHaveTextContent(strings.voice.callHoldsMic);
    expect(within(alert).getByRole('button', { name: liveStrings.hangUp })).toBeEnabled();
    expect(document.querySelector('.voice-meter')).toBeNull();

    await user.click(within(alert).getByRole('button', { name: strings.common.close }));
    expect(above()).toBeEmptyDOMElement();
  });

  it('stand over what the message is made of', () => {
    useDrafts.getState().beginEdit(KEY, { ts: 7, text: 'a queued message' });
    useDrafts.getState().addAttachments(KEY, [file('trace.log', 4)]);
    setup();

    expect(above().children).toHaveLength(2);
    expect(above().firstElementChild).toHaveTextContent(strings.composer.editingQueued);
    expect(above().lastElementChild).toHaveTextContent('trace.log');
  });
});

describe('the files of a message', () => {
  it('are listed with their size, each with a way out of its own', async () => {
    useDrafts.getState().addAttachments(KEY, [file('trace.log', 2048), file('notes.md', 12)]);
    const user = setup();

    const rows = within(above()).getAllByRole('listitem');
    expect(rows.map((row) => row.querySelector('.composer-file-size')?.textContent)).toEqual([
      '2 KiB',
      '12 B',
    ]);
    await user.click(
      screen.getByRole('button', { name: strings.a11y.choice(strings.common.remove, 'trace.log') }),
    );
    expect(within(above()).getAllByRole('listitem')).toHaveLength(1);
    expect(within(above()).getByText('notes.md')).toBeInTheDocument();
  });
});
