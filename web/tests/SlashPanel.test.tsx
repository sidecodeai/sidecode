/**
 * What a slash opens over the field makes room for the menus of the row under it, which open upwards over the same
 * place. What the lists themselves do is in `CommandMenu.test.tsx` and `PastSessionList.test.tsx`.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { claudeAgent, commandsFor } from '../mock/fixtures';
import type { PastSession, SessionState } from '../src/protocol/types';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, session, typed } from './inputHistoryChat';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc: rpcMock, getSocket: () => null, setSocket: () => undefined }));

const { Composer } = await import('../src/features/chat/Composer');

const past = (session_id: string): PastSession => ({
  session_id,
  agent: 'claude',
  cwd: session.cwd,
  title: session_id,
  updated_at: 0,
  listed: false,
});

let clock: ReturnType<typeof pressClock>;
let user: UserEvent;

/** A conversation with every menu that the row can have: on a touch screen, with a turn and a message that waits. */
const page = (state: SessionState = 'running') => (
  <Composer
    session={{ ...session, state }}
    agent={claudeAgent}
    deviceOnline
    queue={[{ id: 'q-1', text: 'Then run the tests.', ts: 1 }]}
    question={null}
    sttEnabled={false}
    commands={commandsFor('claude')}
    onSend={vi.fn()}
    onAnswer={vi.fn()}
    onSetOption={vi.fn()}
    onRemoveQueued={vi.fn()}
    onTakeover={vi.fn()}
    stopping={false}
    onStop={vi.fn()}
    onRunCommand={vi.fn()}
    onOpenSession={vi.fn()}
  />
);

/** What opens a menu, by the beginning of its name; that of the mode and the model goes on with the choice. */
const word = (name: string) => document.querySelector<HTMLElement>(`[aria-haspopup][aria-label^="${name}"]`)!;
const isOpen = (name: string) => word(name).getAttribute('aria-expanded') === 'true';

const MODE = strings.composer.permissionMode;
const MODEL = strings.composer.modelCard;
const MORE = strings.compose.more;
const MENUS = [
  { menu: 'the plus', name: strings.compose.add },
  { menu: 'Up next', name: strings.composer.upNextCount(1) },
  { menu: 'the mode', name: MODE },
  { menu: 'the model', name: MODEL },
  { menu: 'the other ways to send', name: MORE },
];

const commands = () => screen.queryByRole('listbox', { name: strings.commands.menu });
const pastSessions = () => screen.queryByRole('listbox', { name: strings.compose.pastSessions });
const hint = () => screen.queryByRole('note');
const marked = () => screen.getByRole('option', { selected: true });
const asked = (type: string) => rpcMock.mock.calls.filter(([name]) => name === type);

/** Types this, and waits for what it opens. */
async function open(keys: string) {
  const view = render(page());
  await user.click(field());
  await user.keyboard(keys);
  if (keys.startsWith('/resume ')) await screen.findByRole('option', { name: /older/ });
  return view;
}

beforeEach(() => {
  clock = pressClock();
  user = userEvent.setup();
  rpcMock.mockReset();
  rpcMock.mockImplementation((type: string) => {
    if (type !== 'device.sessions') return new Promise(() => undefined);
    return Promise.resolve({ sessions: [past('newer'), past('older')] });
  });
  vi.stubGlobal('matchMedia', (media: string) => ({
    matches: media === '(pointer: coarse)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  hold([typed(1, 'fix the flaky test')]);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('while a menu of the row is open', () => {
  it.each(MENUS)('the list does not show under $menu, and is back as it was', async ({ name }) => {
    await open('/{ArrowDown}{ArrowDown}');
    const row = marked();
    expect(field()).toHaveAttribute('aria-activedescendant', row.id);

    await user.click(word(name));
    expect(isOpen(name)).toBe(true);
    expect(commands()).toBeNull();
    expect(field()).not.toHaveAttribute('aria-activedescendant');

    await user.keyboard('{Escape}');
    expect(isOpen(name)).toBe(false);
    expect(commands()).toBeInTheDocument();
    // The same element, so it is where it was scrolled to as well.
    expect(marked()).toBe(row);
    expect(field()).toHaveAttribute('aria-activedescendant', row.id);
    expect(field()).toHaveValue('/');
  });

  it.each([
    { what: 'the hint of a command', keys: '/code-review ', shown: hint },
    { what: 'the list of past sessions', keys: '/resume {ArrowDown}', shown: pastSessions },
  ])('so it is with $what', async ({ keys, shown }) => {
    await open(keys);
    const before = shown();
    expect(before).toBeInTheDocument();
    await user.click(word(MODEL));
    expect(shown()).toBeNull();
    await user.keyboard('{Escape}');
    expect(shown()).toBe(before);
  });

  it('the past sessions are not asked for again, and keep their row', async () => {
    await open('/resume {ArrowDown}');
    const row = marked();
    await user.click(word(MODEL));
    await user.keyboard('{Escape}');
    expect(marked()).toBe(row);
    expect(asked('device.sessions')).toHaveLength(1);
  });

  it('it waits for the last of them, where the keyboard has opened two', async () => {
    await open('/');
    await user.click(word(MODE));
    word(MODEL).focus();
    await user.keyboard('{Enter}');
    expect([isOpen(MODE), isOpen(MODEL)]).toEqual([true, true]);
    await user.keyboard('{Escape}');
    expect([isOpen(MODE), isOpen(MODEL)]).toEqual([true, false]);
    expect(commands()).toBeNull();
    await user.keyboard('{Escape}');
    expect(commands()).toBeInTheDocument();
  });

  it('nor does it show in the press that goes from one of them to the next', async () => {
    // jsdom reads no stylesheet and holds no button down. This is the rule, and that it is about this panel.
    const pressed = '.composer-bar:has([aria-haspopup]:active) > .slash-panel';
    const css = readFileSync(join(process.cwd(), 'src/features/chat/commandMenu.css'), 'utf8');
    expect(css).toContain(`\n${pressed} {\n  visibility: hidden;\n}\n`);
    await open('/');
    expect(document.querySelector(pressed.replace(':active', ''))).toContainElement(commands());
  });

  it('it is back when the menu goes by itself, as with the turn', async () => {
    const { rerender } = await open('/');
    await user.click(word(MORE));
    expect(commands()).toBeNull();
    rerender(page('idle'));
    expect(word(MORE)).toBeNull();
    expect(commands()).toBeInTheDocument();
  });
});

describe('the press that shuts a menu', () => {
  it.each([
    { list: 'the commands', keys: '/', name: /\/code-review/ },
    { list: 'the past sessions', keys: '/resume ', name: /older/ },
  ])('is over a row of $list by then, and neither takes nor marks it', async ({ keys, name }) => {
    await open(keys);
    const first = marked();
    await user.click(word(MODEL));
    fireEvent.pointerDown(document.body, { pointerType: 'touch' });
    fireEvent.pointerUp(document.body, { pointerType: 'touch' });
    const under = screen.getByRole('option', { name });
    fireEvent.mouseEnter(under);
    fireEvent.click(under);
    expect(marked()).toBe(first);
    expect(field()).toHaveValue(keys);
    expect(asked('session.open')).toEqual([]);

    // The next one is meant for it.
    clock.later();
    fireEvent.mouseEnter(under);
    expect(marked()).toBe(under);
    fireEvent.click(under);
    if (keys === '/') expect(field()).toHaveValue('/code-review ');
    else expect(asked('session.open')).toHaveLength(1);
  });
});
