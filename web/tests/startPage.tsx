/**
 * The new-session page as a person meets it, for the tests about it: the
 * fixtures' two computers, and a gateway that answers for them. A file that uses
 * it mocks `../src/lib/gateway` with a function of its own.
 */
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { devices, HOME, sessions } from '../mock/fixtures';
import { NewSessionPage } from '../src/features/sessions/start/NewSessionPage';
import type { Session } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useOutbox } from '../src/stores/outbox';
import { useSessions } from '../src/stores/sessions';
import { useStart } from '../src/stores/start';
import { strings } from '../src/strings';
import { Address } from './Address';
import { labelled } from './choice';
import { Elsewhere } from './Elsewhere';

type Params = Record<string, unknown>;
type Answers = Record<string, (params: Params) => unknown>;

const used = (...paths: string[]) =>
  paths.map((path, index) => ({ path, last_used: Date.now() - (index + 1) * 60 * 60_000 }));

/** What each computer was used in lately, the newest first. */
const RECENT: Record<string, ReturnType<typeof used>> = {
  'dev-mac': used('/Users/me/dev/gateway', '/Users/me/dev/web', '/Users/me/notes', '/Users/me/dev/ios'),
  'dev-ci': used('/home/ci/builds/api'),
};

/** The session a computer makes of what it was asked for. */
export const madeOf = (params: Params): Session => ({
  ...sessions[0]!,
  session_id: 'ses-new',
  title: '',
  state: 'idle',
  state_detail: null,
  turn: null,
  todos: null,
  device_id: String(params.device_id),
  agent: String(params.agent),
  cwd: String(params.cwd),
});

/** Answers every request the page makes as the fixtures' computers would. */
export function answering(over: Answers = {}) {
  const answers: Answers = {
    'device.dirs': ({ device_id, path }) => ({
      path: path ?? HOME[String(device_id)],
      parent: null,
      entries: [],
      recent: RECENT[String(device_id)],
    }),
    'device.git': () => ({ is_repo: true, branch: 'main', dirty: false }),
    'session.create': (params) => ({ session: madeOf(params) }),
    'session.send': () => ({ accepted: 'sent' }),
    ...over,
  };
  return async (type: string, params: Params): Promise<unknown> => {
    const answer = answers[type];
    if (answer === undefined) throw new Error(`unexpected ${type}`);
    return answer(params);
  };
}

/** Both computers online and nothing started, chosen or written yet. */
export function freshTab(): void {
  useDevices.setState({ devices, loaded: true, error: null, updateErrors: {} });
  useSessions.setState({ sessions: {}, loaded: true, agentFilter: null });
  useConnection.setState({ status: 'open' });
  useChat.getState().reset();
  useOutbox.getState().reset();
  useStart.getState().reset();
  useStart.setState({ leave: null });
}

/** Opens the page, with whatever was open before it. */
export function openStart(address = '/sessions/new?device=dev-mac', ...before: string[]) {
  return render(
    <MemoryRouter initialEntries={[...before, address]} initialIndex={before.length}>
      <Address />
      <Routes>
        <Route path="/sessions/new" element={<NewSessionPage />} />
        <Route path="*" element={<Elsewhere />} />
      </Routes>
    </MemoryRouter>,
  );
}

export const address = () => screen.getByTestId('address').textContent;
export const field = () => screen.getByRole('textbox', { name: strings.start.placeholder });
export const begin = () => screen.getByRole('button', { name: strings.start.begin });
export const computer = () => screen.getByRole('button', { name: labelled(strings.start.chooseDevice) });
export const folder = () =>
  screen.getByRole('button', { name: labelled(strings.newSession.workingDirectory) });

/** The page once the computer has said which folder it starts in. */
export async function settled(): Promise<void> {
  await screen.findByRole('button', { name: /^Folder, [~/]/ });
}
