/**
 * The capsule at the end of the conversation's header: To-dos with how far the agent is through its
 * list, Board with how many tasks are open, and "…" for the rest. Each opens a panel under it, one
 * at a time, and gives focus back when it goes. On a phone the first two are in the menu "…" opens.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { Modal } from '../src/components/Modal';
import { ChatHeader } from '../src/features/chat/ChatHeader';
import { useBoards } from '../src/stores/board';
import { useConnection } from '../src/stores/connection';
import { useSettings } from '../src/stores/settings';
import { sessionKey } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { claudeAgent, devices, sessions } from '../mock/fixtures';
import { phoneWidth } from './phoneWidth';
import type { Board, BoardItem, Session, Subagent, TodoItem } from '../src/protocol/types';

const session: Session = { ...sessions[0]!, todos: null };

const todo = (id: string, status: TodoItem['status']): TodoItem => ({ id, text: `step ${id}`, status });
const TODOS = [todo('1', 'completed'), todo('2', 'in_progress'), todo('3', 'pending'), todo('4', 'pending')];

const boardItem = (id: string, status: BoardItem['status']): BoardItem => ({
  id,
  text: `task ${id}`,
  status,
  created_at: 1,
  updated_at: 1,
});

function holdsBoard(open: number) {
  const items = Array.from({ length: open }, (_, i) => boardItem(`t${i}`, 'todo'));
  const board: Board = {
    session_id: session.session_id,
    device_id: session.device_id,
    revision: 1,
    items,
    updated_at: Date.now(),
    partial: false,
  };
  useBoards.setState({
    boards: {
      [sessionKey(session.device_id, session.session_id)]: {
        board,
        status: { state: 'current', reason: null },
      },
    },
  });
}

function header(over: { session?: Session; todos?: TodoItem[] } = {}) {
  return render(
    <MemoryRouter>
      <ChatHeader
        session={over.session ?? session}
        agent={claudeAgent}
        device={devices[0]!}
        todos={over.todos ?? TODOS}
      />
    </MemoryRouter>,
  );
}

const cell = (name: string): HTMLElement => screen.getByRole('button', { name });
const more = (): HTMLElement => cell(strings.bar.more);
const panel = (name: string): HTMLElement | null => screen.queryByRole('dialog', { name });

beforeEach(() => {
  useSettings.setState({ language: 'en', timelineDetail: 'simple' });
  useBoards.getState().reset();
  useConnection.setState({ board: { enabled: true } });
});

afterEach(() => {
  vi.unstubAllGlobals();
  useConnection.setState({ board: null });
  useSettings.setState({ language: 'en' });
});

describe('To-dos', () => {
  it('says how far the agent is, and opens the list with where each item stands', async () => {
    header();
    expect(cell('To-dos 1/4')).toHaveAttribute('aria-expanded', 'false');

    await userEvent.click(cell('To-dos 1/4'));

    expect(cell('To-dos 1/4')).toHaveAttribute('aria-expanded', 'true');
    const items = within(panel('To-dos')!).getAllByRole('listitem');
    expect(items.map((item) => item.textContent)).toEqual(['step 1', 'step 2', 'step 3', 'step 4']);
    expect(items.map((item) => within(item).getByRole('img').getAttribute('aria-label'))).toEqual([
      strings.common.done,
      strings.chat.board.doing,
      strings.chat.board.todo,
      strings.chat.board.todo,
    ]);
  });

  it('is drawn in both details of the timeline', () => {
    for (const timelineDetail of ['simple', 'detailed'] as const) {
      useSettings.setState({ timelineDetail });
      const view = header();
      expect(cell('To-dos 1/4')).toBeInTheDocument();
      view.unmount();
    }
  });

  it("goes by the session's summary until the list itself has come", () => {
    header({ session: { ...session, todos: { done: 2, total: 5 } }, todos: [] });

    expect(cell('To-dos 2/5')).toBeInTheDocument();
  });

  it('is not drawn for an agent that keeps no list', () => {
    header({ todos: [] });

    expect(screen.queryByRole('button', { name: /^To-dos/ })).toBeNull();
  });

  it('closes with the list the agent drops, and stays closed when there is one again', async () => {
    const view = header();
    await userEvent.click(cell('To-dos 1/4'));
    const again = (todos: TodoItem[]) =>
      view.rerender(
        <MemoryRouter>
          <ChatHeader session={session} agent={claudeAgent} device={devices[0]!} todos={todos} />
        </MemoryRouter>,
      );

    again([]);
    expect(panel('To-dos')).toBeNull();
    again(TODOS);
    expect(cell('To-dos 1/4')).toBeInTheDocument();
    expect(panel('To-dos')).toBeNull();
  });
});

describe('Board', () => {
  it('counts what is open, and nothing where nothing is', () => {
    holdsBoard(3);
    const some = header();
    expect(cell('Board 3')).toBeInTheDocument();
    some.unmount();

    holdsBoard(0);
    header();
    expect(cell('Board')).toBeInTheDocument();
  });

  it('is not drawn on a gateway that keeps no boards', () => {
    useConnection.setState({ board: { enabled: false } });
    header();

    expect(screen.queryByRole('button', { name: /^Board/ })).toBeNull();
  });
});

it('says it all in 中文', async () => {
  useSettings.setState({ language: 'zh-Hans' });
  holdsBoard(3);
  header();

  expect(cell('待办 1/4')).toBeInTheDocument();
  expect(cell('看板 3')).toBeInTheDocument();
  await userEvent.click(cell('更多'));
  expect(screen.getByRole('menu', { name: '关于这个会话' })).toBeInTheDocument();
});

describe('a panel', () => {
  it('takes focus, and gives it back to its cell on Escape', async () => {
    header();
    await userEvent.click(cell('To-dos 1/4'));
    expect(panel('To-dos')).toHaveFocus();

    await userEvent.keyboard('{Escape}');

    expect(panel('To-dos')).toBeNull();
    expect(cell('To-dos 1/4')).toHaveFocus();
  });

  it('closes on a second press of its cell and on a press outside, which keeps its own focus', async () => {
    header();
    await userEvent.click(cell('To-dos 1/4'));
    await userEvent.click(cell('To-dos 1/4'));
    expect(panel('To-dos')).toBeNull();

    await userEvent.click(cell('To-dos 1/4'));
    await userEvent.click(document.body);
    expect(panel('To-dos')).toBeNull();
  });

  it('stays while it is pressed in itself', async () => {
    header();
    await userEvent.click(cell('To-dos 1/4'));
    await userEvent.click(screen.getByText('step 3'));

    expect(panel('To-dos')).toBeInTheDocument();
  });

  it('stays under a dialog the page brings up over it, however that is pressed', async () => {
    header();
    await userEvent.click(cell('To-dos 1/4'));
    render(
      <Modal open onClose={vi.fn()} title="Sure?">
        <p>Because</p>
      </Modal>,
    );

    await userEvent.click(screen.getByText('Because'));

    expect(panel('To-dos')).toBeInTheDocument();
  });

  it('gives way to the next one', async () => {
    holdsBoard(3);
    header();
    await userEvent.click(cell('To-dos 1/4'));
    await userEvent.click(cell('Board 3'));

    expect(panel('To-dos')).toBeNull();
    expect(panel(strings.chat.board.title)).toHaveTextContent('task t0');
  });
});

describe('on a phone', () => {
  beforeEach(() => {
    phoneWidth();
    holdsBoard(3);
  });

  it('is "…" alone, with To-dos and Board first in its menu', async () => {
    header();
    const capsule = more().closest<HTMLElement>('.chat-capsule')!;
    expect(within(capsule).getAllByRole('button')).toEqual([more()]);

    await userEvent.click(more());

    const items = within(screen.getByRole('menu')).getAllByRole('menuitem');
    expect(items.slice(0, 2).map((item) => item.textContent)).toEqual(['To-dos 1/4', 'Board 3']);
  });

  it('opens the same panels from there, and focus goes back to "…"', async () => {
    header();
    for (const [item, title] of [
      ['To-dos 1/4', 'To-dos'],
      ['Board 3', strings.chat.board.title],
    ] as const) {
      await userEvent.click(more());
      await userEvent.click(screen.getByRole('menuitem', { name: item }));

      expect(screen.queryByRole('menu')).toBeNull();
      expect(panel(title)).toHaveFocus();
      await userEvent.keyboard('{Escape}');
      expect(more()).toHaveFocus();
    }
  });
});

describe('the sub-agents (A76)', () => {
  // Only the date stands still: the panel's own timers run.
  const now = Date.now();
  beforeEach(() => void vi.useFakeTimers({ toFake: ['Date'], now }));
  afterEach(() => void vi.useRealTimers());

  const agent = (id: string, state: Subagent['state'], more: Partial<Subagent> = {}): Subagent => ({
    id,
    name: `agent ${id}`,
    task: `task of ${id}`,
    state,
    started_at: now - 65_000,
    ended_at: state === 'working' ? null : now,
    ...more,
  });
  const items = [agent('1', 'working'), agent('2', 'idle'), agent('3', 'failed'), agent('4', 'done', { name: '' })];
  const withAgents: Session = { ...session, subagents: { working: 1, items } };

  it('have a cell with how many work, and a panel that says who each is and how it is doing', async () => {
    const user = userEvent.setup();
    header({ session: withAgents });
    await user.click(cell(`${strings.bar.subagents} 1`));
    const open = panel(strings.bar.subagents)!;
    const rows = within(open).getAllByRole('listitem');
    expect(rows).toHaveLength(4);
    expect(rows[0]).toHaveTextContent('agent 1');
    expect(rows[0]).toHaveTextContent('1m 5s');
    expect(rows[0]).toHaveTextContent('task of 1');
    expect(rows[1]).toHaveTextContent(strings.subagents.states.idle);
    expect(rows[2]).toHaveTextContent(strings.subagents.states.failed);
    // One without a name goes by its task, which is not said twice.
    expect(rows[3]).toHaveTextContent(`task of 4${strings.subagents.states.done}`);
    expect(within(open).queryByRole('button')).toBeNull();
  });

  it('are not mentioned where there are none', () => {
    header();
    expect(screen.queryByText(strings.bar.subagents)).toBeNull();
  });

  it('are in the menu on a phone', async () => {
    phoneWidth();
    const user = userEvent.setup();
    header({ session: withAgents });
    await user.click(more());
    await user.click(screen.getByRole('menuitem', { name: `${strings.bar.subagents} 1` }));
    expect(panel(strings.bar.subagents)).toBeInTheDocument();
  });
});
