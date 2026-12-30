/**
 * The earlier messages on a touch screen, which has no Up and Down: the plus of the composer opens a menu,
 * and that a list of them (`docs/DESIGN.md` § "The composer").
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ComponentProps } from 'react';
import { claudeAgent } from '../mock/fixtures';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, Pages, replied, session, typed } from './inputHistoryChat';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const { Composer } = await import('../src/features/chat/Composer');

const words = strings.compose;
/** A conversation that is shared with a terminal, by an agent that takes no files there. */
const NO_FILES = {
  session: { ...session, control: 'shared' as const },
  agent: { ...claudeAgent, shared_attachments: false },
};

let pages: Pages;
let onSend: ReturnType<typeof vi.fn<(text: string) => Promise<void>>>;

/** An IntersectionObserver the test drives. */
class Sight {
  static ends: Sight[] = [];
  constructor(readonly callback: IntersectionObserverCallback) {}
  observe() {
    Sight.ends.push(this);
  }
  disconnect() {
    Sight.ends = Sight.ends.filter((end) => end !== this);
  }
  /** The end of the list is in sight. */
  static comes() {
    const [end] = Sight.ends;
    const sighting = { isIntersecting: true } as IntersectionObserverEntry;
    act(() => end?.callback([sighting], end as unknown as IntersectionObserver));
  }
}

function open(props: Partial<ComponentProps<typeof Composer>> = {}) {
  render(
    <Composer
      session={session}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled={false}
      {...props}
      onSend={onSend}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
}

const plus = () => screen.getByRole('button', { name: words.add });
const list = () => screen.getByRole('dialog', { name: words.earlier });
const rows = () =>
  within(list())
    .queryAllByRole('listitem')
    .map((row) => row.textContent);

async function openList(): Promise<void> {
  await userEvent.click(plus());
  await userEvent.click(screen.getByRole('button', { name: words.earlier }));
}

beforeEach(() => {
  pages = new Pages();
  rpcMock.mockReset();
  rpcMock.mockImplementation(pages.rpc);
  onSend = vi.fn().mockResolvedValue(undefined);
  Sight.ends = [];
  vi.stubGlobal('IntersectionObserver', Sight);
  vi.stubGlobal('matchMedia', (media: string) => ({
    media,
    matches: media === '(pointer: coarse)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  hold([typed(1, 'fix the flaky test'), replied(2), typed(3, 'run it again\nand tell me')]);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('the plus', () => {
  it('has the files and, last, the earlier messages', async () => {
    open();
    await userEvent.click(plus());
    const items = within(screen.getByRole('list')).getAllByRole('button');
    expect(items.map((item) => item.textContent)).toEqual([words.attach, words.earlier]);
  });

  it('opens the browser’s own dialog for files, whose input outlives the menu', async () => {
    const picks = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => undefined);
    open();
    await userEvent.click(plus());
    await userEvent.click(screen.getByRole('button', { name: words.attach }));
    expect(picks).toHaveBeenCalledOnce();
    expect(screen.queryByText(words.earlier)).toBeNull();

    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(['x'], 'trace.log')] } });
    await waitFor(() => expect(draftOf(KEY)(useDrafts.getState()).attachments).toHaveLength(1));
    picks.mockRestore();
  });

  it('is there for the earlier messages alone where the agent takes no files', async () => {
    open(NO_FILES);
    await userEvent.click(plus());
    const items = within(screen.getByRole('list')).getAllByRole('button');
    expect(items.map((item) => item.textContent)).toEqual([words.earlier]);
  });

  it('goes straight to the files where there are no earlier messages, and is gone without either', () => {
    hold([replied(1)]);
    open();
    expect(screen.getByRole('button', { name: words.attach })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: words.add })).toBeNull();
    cleanup();

    open(NO_FILES);
    expect(document.querySelector('.composer-box-lead')).toBeEmptyDOMElement();
  });

  it('offers them where older pages may have some', () => {
    hold([replied(1)], { historyHasMore: true });
    open();
    expect(plus()).toBeEnabled();
  });

  it('does not offer them while a queued message is edited or the computer is offline', () => {
    useDrafts.getState().beginEdit(KEY, { ts: 7, text: 'then ship it' });
    open();
    expect(screen.queryByRole('button', { name: words.add })).toBeNull();
    cleanup();

    useDrafts.getState().endEdit(KEY);
    open({ deviceOnline: false });
    expect(screen.queryByRole('button', { name: words.add })).toBeNull();
  });
});

describe('the list', () => {
  it('has the newest first, and a press writes one into the field and sends nothing', async () => {
    open();
    await openList();
    expect(rows()).toEqual(['run it again\nand tell me', 'fix the flaky test']);

    await userEvent.click(within(list()).getByRole('button', { name: 'fix the flaky test' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(field()).toHaveValue('fix the flaky test');
    expect(field()).toHaveFocus();
    expect(field().selectionStart).toBe('fix the flaky test'.length);
    expect(onSend).not.toHaveBeenCalled();
  });

  it('has the draft on top once an input is shown, and gives it back', async () => {
    useDrafts.getState().setText(KEY, 'half a thought');
    open();
    await openList();
    expect(rows()).toHaveLength(2);
    await userEvent.click(within(list()).getByRole('button', { name: 'fix the flaky test' }));

    await openList();
    expect(rows()[0]).toBe(`${words.yourDraft}half a thought`);
    await userEvent.click(within(list()).getByRole('button', { name: /half a thought/ }));
    expect(field()).toHaveValue('half a thought');
    expect(field()).toHaveFocus();
    expect(draftOf(KEY)(useDrafts.getState()).walk).toBeNull();
  });

  it('lays out no more of a long one than its lines can show', async () => {
    const log = 'line of a log\n'.repeat(500);
    hold([typed(1, log)]);
    open();
    await openList();
    expect(rows()[0]!.length).toBeLessThan(1_000);
    await userEvent.click(within(list()).getByRole('button', { name: /line of a log/ }));
    expect(field()).toHaveValue(log);
  });

  it('leaves the field as it was when it is closed', async () => {
    open();
    await openList();
    await userEvent.click(within(list()).getByRole('button', { name: strings.common.close }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(field()).toHaveValue('');
  });
});

describe('the end of the list', () => {
  beforeEach(() => hold([replied(8), typed(9, 'ship it')], { historyHasMore: true }));

  it('reads older ones once it is in sight, and goes on while it is', async () => {
    open();
    await openList();
    expect(within(list()).getByRole('status')).toHaveTextContent(words.earlierLoading);
    expect(pages.count).toBe(0);

    Sight.comes();
    expect(pages.count).toBe(1);
    await pages.come([typed(5, 'run it again')], true);
    expect(rows()).toEqual(['ship it', 'run it again']);

    Sight.comes();
    await pages.come([typed(1, 'fix the flaky test')]);
    expect(rows()).toEqual(['ship it', 'run it again', 'fix the flaky test']);
    expect(within(list()).queryByRole('status')).toBeNull();
    expect(screen.queryByText(words.earlierNone)).toBeNull();
  });

  it('says that older ones could not be read, and reads them on Retry', async () => {
    open();
    await openList();
    Sight.comes();
    await pages.fail();
    expect(within(list()).getByRole('status')).toHaveTextContent(words.earlierFailed);

    await userEvent.click(within(list()).getByRole('button', { name: strings.common.retry }));
    Sight.comes();
    await pages.come([typed(1, 'fix the flaky test')]);
    expect(rows()).toEqual(['ship it', 'fix the flaky test']);
  });

  it('says that there are none once the beginning is reached without one', async () => {
    hold([replied(8)], { historyHasMore: true });
    open();
    await openList();
    Sight.comes();
    await pages.come([replied(1)]);
    expect(within(list()).getByText(words.earlierNone)).toBeInTheDocument();
    expect(rows()).toEqual([]);
  });
});
