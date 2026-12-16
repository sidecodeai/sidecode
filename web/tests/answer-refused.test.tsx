/**
 * An answer the gateway refuses with `not_found` is to a question that ended before the answer
 * reached it, answered in the terminal or another app: its card says what happened, so no banner
 * goes up. Any other refusal of an answer still puts one up.
 */
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { claudeAgent, devices } from '../mock/fixtures';
import { ChatPage } from '../src/features/chat/ChatPage';
import { RequestError } from '../src/lib/ws';
import type { QuestionEvent, Session } from '../src/protocol/types';
import { useAuth } from '../src/stores/auth';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useOutbox } from '../src/stores/outbox';
import { keyOf, useSessions } from '../src/stores/sessions';
import { applyEvent, emptyTimeline } from '../src/stores/timeline';
import { strings } from '../src/strings';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

// jsdom has no scrolling, and the timeline scrolls itself to the latest row on mount.
const nativeScrollTo = HTMLElement.prototype.scrollTo;
beforeAll(() => {
  HTMLElement.prototype.scrollTo = function scrollToStub() {
    // Nothing to scroll here.
  } as HTMLElement['scrollTo'];
});
afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

const ME = 'dev';
const device = { ...devices[0]!, agents: [claudeAgent] };

const session: Session = {
  session_id: 'ses-q',
  device_id: device.device_id,
  agent: 'claude',
  title: 'Pick a branch',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'needs_input',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 1,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};
const key = keyOf(session);

const question = (status: QuestionEvent['status'], by?: QuestionEvent['by']): QuestionEvent =>
  ({
    seq: status === 'pending' ? 1 : 2,
    ts: 1,
    kind: 'question',
    block_id: 'q-block',
    request_id: 'req-1',
    status,
    ...(by ? { by } : {}),
    questions: [
      {
        id: 'q1',
        prompt: 'Which branch?',
        options: [{ id: 'main', label: 'main' }],
        multi: false,
        allow_text: true,
      },
    ],
  }) as unknown as QuestionEvent;

/** The conversation as `open()` leaves it, its timeline holding `events`. */
function holds(...events: QuestionEvent[]) {
  useChat.setState({
    sessions: {
      [key]: {
        key,
        deviceId: session.device_id,
        sessionId: session.session_id,
        timeline: events.reduce(applyEvent, emptyTimeline()),
        todos: [],
        todosSeq: 0,
        queue: [],
        queueSeq: 0,
        usage: null,
        subscription: 'live',
        historyLoading: false,
        historyHasMore: false,
        historyLoaded: true,
        pagesAsked: 1,
        repairing: false,
        generation: 0,
        error: null,
        closedSeq: null,
      },
    },
  });
}

function renderChat() {
  render(
    <MemoryRouter initialEntries={[`/sessions/${session.device_id}/${session.session_id}`]}>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

const answers = () => rpcMock.mock.calls.filter(([method]) => method === 'session.answer');
const banner = () => document.querySelector('.action-error');

beforeEach(() => {
  rpcMock.mockReset();
  rpcMock.mockResolvedValue({});
  useAuth.setState({ username: ME });
  useSessions.setState({ sessions: { [key]: session }, loaded: true, agentFilter: null });
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useOutbox.setState({ pending: {} });
  // Never 'open', so the page does not subscribe over the mocked socket.
  useConnection.setState({ status: 'closed' });
  holds(question('pending'));
});

describe('an answer the gateway refuses', () => {
  const refuse = (code: string) =>
    rpcMock.mockImplementation(async (method: string) => {
      if (method === 'session.answer') throw new RequestError({ code, message: `${code} message` });
      return {};
    });

  it('with not_found puts up no banner', async () => {
    refuse('not_found');
    const user = userEvent.setup();
    renderChat();
    await user.click(screen.getByRole('button', { name: 'main' }));
    await user.click(screen.getByRole('button', { name: strings.chat.submitAnswer }));

    await waitFor(() => expect(answers()).toHaveLength(1));
    await act(async () => undefined);
    expect(banner()).toBeNull();
  });

  it('with any other code says so, as before', async () => {
    refuse('device_offline');
    const user = userEvent.setup();
    renderChat();
    await user.click(screen.getByRole('button', { name: 'main' }));
    await user.click(screen.getByRole('button', { name: strings.chat.submitAnswer }));

    await waitFor(() => expect(banner()).not.toBeNull());
    expect(answers()).toHaveLength(1);
  });
});
