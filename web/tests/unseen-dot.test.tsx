/**
 * A47: a session whose `unseen` is true carries a dot on every row that draws
 * it, in the blue of something new to read, at the end of the row's second
 * line, and a screen reader hears "not yet opened". The conversation in front
 * of the person draws none: it is being looked at, and its `session.seen` is on
 * the way.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import { Sidebar } from '../src/features/chat/Sidebar';
import { useDevices } from '../src/stores/devices';
import { useFront } from '../src/stores/front';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { stringTables } from '../src/strings';
import { devices, sessions } from '../mock/fixtures';
import type { Session } from '../src/protocol/types';

const index = (list: Session[]): Record<string, Session> =>
  Object.fromEntries(list.map((s) => [keyOf(s), s]));

const MARKED = 'Migrate web to Vite 6';
const QUIET = 'Fix flaky auth test';
/** In its device's Archive because the CLI exited, and because it was archived by hand. */
const EXITED = 'Rewrite the pairing docs';
const FILED = 'Sketch the pairing QR flow';

beforeEach(() => {
  useDevices.setState({ devices, loaded: true, error: null });
  useSessions.setState({ sessions: index(sessions), loaded: true, agentFilter: null });
  useSettings.setState({ collapsedDevices: [], archiveExpanded: [], language: 'en' });
  useFront.setState({ key: null });
});

afterEach(() => {
  useSettings.setState({ language: 'en' });
  useFront.setState({ key: null });
});

const renderSessions = () =>
  render(
    <MemoryRouter>
      <SessionsPage />
    </MemoryRouter>,
  );

/** The sidebar of the chat page, with that page's conversation in front or not. */
const renderSidebar = (activeKey: string | null = null, inFront = false) => {
  useFront.setState({ key: inFront ? activeKey : null });
  return render(
    <MemoryRouter>
      <Sidebar activeKey={activeKey} deviceId={null} onNewSession={vi.fn()} />
    </MemoryRouter>,
  );
};

/** The control a row opens its session with, by the title it prints. */
function rowButton(title: string): HTMLElement {
  const button = screen.getByText(title).closest('button');
  if (!button) throw new Error(`no row for ${title}`);
  return button;
}

const dotIn = (title: string): Element | null => rowButton(title).querySelector('.unseen-dot');

/** Puts the mark on, or takes it off, the way a `session.updated` does. */
function mark(title: string, unseen: boolean): void {
  const found = Object.values(useSessions.getState().sessions).find((s) => s.title === title);
  if (!found) throw new Error(`no session ${title}`);
  const { unseen: _drop, ...rest } = found;
  act(() => useSessions.getState().upsert(unseen ? { ...rest, unseen: true } : rest));
}

const css = (path: string[]): string =>
  readFileSync(join(process.cwd(), 'src', ...path), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

/** The declarations of the first rule whose selector is exactly `selector`. */
function rule(source: string, selector: string): string {
  const start = source.indexOf(`${selector} {`);
  expect(start, `${selector} is missing`).toBeGreaterThan(-1);
  return source.slice(source.indexOf('{', start) + 1, source.indexOf('}', start));
}

describe('the dot on the Sessions page', () => {
  it('is drawn on the row of the session the gateway marked, and on no other', () => {
    renderSessions();

    expect(dotIn(MARKED)).not.toBeNull();
    expect(dotIn(QUIET)).toBeNull();
    expect(document.querySelectorAll('.unseen-dot')).toHaveLength(1);
  });

  it('ends the second line, after where the session runs', () => {
    renderSessions();
    const line = rowButton(MARKED).querySelector('.session-item-now');

    expect(dotIn(MARKED)?.parentElement).toBe(line);
    expect(dotIn(MARKED)?.previousElementSibling).toHaveClass('session-item-path');
  });

  it('is heard as "not yet opened" after the row’s own name', () => {
    renderSessions();
    const row = rowButton(MARKED);

    expect(row).toHaveAccessibleName(new RegExp(`^${MARKED}, `));
    expect(row).toHaveAccessibleDescription('not yet opened');
    expect(dotIn(MARKED)?.getAttribute('aria-hidden')).toBe('true');
    expect(rowButton(QUIET)).not.toHaveAttribute('aria-describedby');
  });

  it('comes with a session.updated and goes with the next one', () => {
    renderSessions();

    mark(QUIET, true);
    expect(dotIn(QUIET)).not.toBeNull();
    expect(rowButton(QUIET)).toHaveAccessibleDescription('not yet opened');

    mark(QUIET, false);
    expect(dotIn(QUIET)).toBeNull();
    expect(rowButton(QUIET)).not.toHaveAttribute('aria-describedby');
  });

  it('leaves the title and the time as they were', () => {
    renderSessions();
    const head = () => rowButton(QUIET).querySelector('.session-item-head')?.innerHTML;
    const before = head();

    mark(QUIET, true);

    expect(before).toContain(QUIET);
    expect(head()).toBe(before);
  });

  it('is said in Chinese when the app is', () => {
    useSettings.setState({ language: 'zh-Hans' });
    renderSessions();

    expect(rowButton(MARKED)).toHaveAccessibleDescription(
      stringTables['zh-Hans'].sessions.unseen,
    );
    expect(stringTables['zh-Hans'].sessions.unseen).toBe('未查看');
  });
});

describe('the dot in the chat sidebar', () => {
  it('is drawn on the marked row, after what its second line says', () => {
    renderSidebar();
    const line = rowButton(MARKED).querySelector('.session-item-now');

    expect(dotIn(MARKED)?.parentElement).toBe(line);
    expect(line?.firstElementChild).toHaveClass('session-item-words');
    expect(dotIn(QUIET)).toBeNull();
  });

  it('is heard as "not yet opened", apart from the row’s name', () => {
    renderSidebar();
    const row = rowButton(MARKED);

    expect(row).toHaveAccessibleDescription('not yet opened');
    expect(row).not.toHaveAccessibleName(/not yet opened/);
  });

  it('is not drawn on the conversation the person has in front of them', () => {
    const vite = sessions.find((s) => s.title === MARKED)!;
    renderSidebar(keyOf(vite), true);

    expect(dotIn(MARKED)).toBeNull();
    expect(rowButton(MARKED)).not.toHaveAttribute('aria-describedby');
  });

  it('is drawn on the open conversation while its window is behind another', () => {
    const vite = sessions.find((s) => s.title === MARKED)!;
    renderSidebar(keyOf(vite), false);

    expect(dotIn(MARKED)).not.toBeNull();
  });
});

describe('a session in the Archive', () => {
  beforeEach(() => {
    useSettings.setState({ archiveExpanded: sessions.map((s) => s.device_id) });
  });

  it('draws no dot on the Sessions page, whatever mark a copy of it carries', () => {
    mark(EXITED, true);
    mark(FILED, true);
    renderSessions();

    expect(rowButton(EXITED)).toBeInTheDocument();
    expect(rowButton(FILED)).toBeInTheDocument();
    expect(dotIn(EXITED)).toBeNull();
    expect(dotIn(FILED)).toBeNull();
    expect(rowButton(EXITED)).not.toHaveAttribute('aria-describedby');
    expect(document.querySelectorAll('.unseen-dot')).toHaveLength(1);
  });

  it('draws none in the chat sidebar either', () => {
    mark(EXITED, true);
    mark(FILED, true);
    renderSidebar();

    expect(rowButton(EXITED)).toBeInTheDocument();
    expect(dotIn(EXITED)).toBeNull();
    expect(dotIn(FILED)).toBeNull();
    expect(document.querySelectorAll('.unseen-dot')).toHaveLength(1);
  });
});

describe('how the dot is drawn', () => {
  /**
   * A row draws its buttons over the end of the title's line. The dot is on the
   * line below, in the flow, so they never cover it.
   */
  it('is an 8 px disc in the blue, at the end of the second line', () => {
    const row = css(['features', 'sessions', 'sessionLine.css']);
    const dot = rule(row, '.unseen-dot');

    expect(dot).not.toContain('position');
    expect(dot).toContain('background: var(--unseen)');
    expect(dot).toContain('width: var(--unseen-dot)');
    expect(dot).toContain('height: var(--unseen-dot)');
    expect(rule(css(['styles', 'tokens.css']), ':root')).toContain('--unseen-dot: 8px');
    // The words before it take the line, which leaves it at the end.
    expect(rule(row, '.session-item-words')).toContain('flex: 1');
  });
});
