/**
 * A narrow window with large text: a dialog's footer puts its buttons on more lines and wraps a
 * label too long for the width inside its button, so "Agree and continue" is never cut off; the
 * top bar's tabs cut their labels short with an ellipsis rather than run under the account button
 * or widen the page; the Sessions page puts New session under its title and keeps the search field
 * inside the page; a session row, a device row and the conversation header grow with their text
 * instead of letting it run into what is next to them.
 * jsdom lays nothing out, so the rules are read from the stylesheets, and where there is room they
 * change nothing: a box that grows has the height it always had as its floor.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { claudeAgent, devices, sessions as sessionFixtures } from '../mock/fixtures';
import { ChatHeader } from '../src/features/chat/ChatHeader';
import { DictationConsent } from '../src/features/consent/DictationConsent';
import { DevicesPage } from '../src/features/devices/DevicesPage';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import { AppLayout } from '../src/layout/AppLayout';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';

const stylesheet = (...path: string[]): string =>
  readFileSync(join(process.cwd(), 'src', ...path), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

/** The body of the at-rule `header` opens, braces balanced. */
function atRule(css: string, header: string): string {
  const open = css.indexOf('{', css.indexOf(`${header} {`));
  expect(css.indexOf(`${header} {`), `${header} is missing`).toBeGreaterThan(-1);
  let depth = 0;
  for (let i = open; i < css.length; i += 1) {
    if (css[i] === '{') depth += 1;
    if (css[i] === '}' && --depth === 0) return css.slice(open + 1, i);
  }
  throw new Error(`${header} has no closing brace`);
}

/** The declarations of the first rule with exactly this selector, as property → value. */
function rule(css: string, selector: string): Record<string, string> {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const found = new RegExp(`(?:^|})\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(css);
  expect(found, `${selector} has no rule`).not.toBeNull();
  return Object.fromEntries(
    (found?.[1] ?? '')
      .split(';')
      .map((line) => line.split(':').map((part) => part.trim()))
      .filter((pair): pair is [string, string] => pair.length === 2 && pair[0] !== ''),
  );
}

const ui = stylesheet('components', 'ui.css');
const overlay = stylesheet('components', 'overlay.css');
const layout = stylesheet('layout', 'layout.css');
const sessions = stylesheet('features', 'sessions', 'sessions.css');
const devicesCss = stylesheet('features', 'devices', 'devices.css');
const chat = stylesheet('features', 'chat', 'chat.css');
const sidebar = stylesheet('features', 'chat', 'sidebar.css');
const settingsCss = stylesheet('features', 'settings', 'settings.css');
const tokens = stylesheet('styles', 'tokens.css');

/** A token's value in px, from `tokens.css`. */
function px(token: string): number {
  const found = new RegExp(`${token}:\\s*(\\d+(?:\\.\\d+)?)px;`).exec(tokens);
  expect(found, `${token} is not a px token`).not.toBeNull();
  return Number(found?.[1]);
}

/** A declaration that names a token, `var(--sp-2) …`, read as the token's px. */
const tokenPx = (value: string | undefined): number => px(/var\((--[\w-]+)\)/.exec(value ?? '')?.[1] ?? '');

describe("a dialog's footer", () => {
  it('wraps its buttons and their labels', () => {
    expect(rule(overlay, '.modal-foot')['flex-wrap']).toBe('wrap');
    expect(rule(overlay, '.modal-foot .btn')).toMatchObject({
      'max-width': '100%',
      height: 'auto',
      'white-space': 'normal',
    });
  });

  it('keeps every button at least as tall as it always was', () => {
    expect(rule(overlay, '.modal-foot .btn')['min-height']).toBe(rule(ui, '.btn').height);
    expect(rule(overlay, '.modal-foot .btn.small')['min-height']).toBe(rule(ui, '.btn.small').height);
    expect(rule(overlay, '.modal-foot .btn.block')['min-height']).toBe(rule(ui, '.btn.block').height);
  });

  it("holds a permission's two buttons", () => {
    render(
      <MemoryRouter>
        <DictationConsent open onClose={vi.fn()} />
      </MemoryRouter>,
    );
    const foot = document.querySelector<HTMLElement>('.modal-foot');
    if (!foot) throw new Error('no footer');
    expect(within(foot).getAllByRole('button').map((button) => button.textContent)).toEqual([
      strings.consent.notNow,
      strings.consent.agree,
    ]);
  });
});

describe('the top bar', () => {
  beforeEach(() => {
    useSettings.setState({ language: 'en' });
    useAuth.setState({ status: 'signed-in', username: 'alice', role: 'admin', config: null });
    useConnection.setState({ status: 'open' });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 404 })));
  });

  afterEach(() => vi.unstubAllGlobals());

  it('lets the tabs give way and keeps the account button whole', () => {
    expect(rule(layout, '.tabs')['min-width']).toBe('0');
    expect(rule(layout, '.tab')['min-width']).toBe('0');
    expect(rule(layout, '.tab-label')).toMatchObject({
      'min-width': '0',
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
      'white-space': 'nowrap',
    });
    expect(rule(layout, '.topbar-right').flex).toBe('none');
  });

  it('puts each label in the part that is cut short, and names the tab in full', () => {
    render(
      <MemoryRouter initialEntries={['/settings']}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route path="*" element={null} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );
    const nav = screen.getByRole('navigation', { name: strings.nav.primary });
    for (const name of [strings.nav.devices, strings.nav.sessions, strings.nav.settings]) {
      const tab = within(nav).getByRole('link', { name });
      expect(tab.querySelector('.tab-label')).toHaveTextContent(name);
    }
  });
});

describe("a page's head", () => {
  it('puts the actions under the title only when its longest word does not fit beside them', () => {
    expect(rule(layout, '.page-head')['flex-wrap']).toBe('wrap');
    // A title whose basis is nothing wraps the row only when its narrowest, the longest word, does not fit.
    expect(rule(layout, '.page-head > :first-child').flex).toBe('1 1 0');
    expect(rule(layout, '.page-head > :first-child')['min-width']).toBeUndefined();
    expect(rule(layout, '.page-head > .btn')).toMatchObject({
      'max-width': '100%',
      height: 'auto',
      'min-height': rule(ui, '.btn').height,
      'white-space': 'normal',
    });
  });

  it('has the title first and the action beside it on Devices', () => {
    useSettings.setState({ language: 'en' });
    useDevices.setState({ devices, loaded: true, error: null });
    useSessions.setState({ sessions: {}, loaded: true });
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    const heading = screen.getByRole('heading', { level: 1, name: strings.devices.title });
    const head = heading.closest('.page-head');
    expect(head?.firstElementChild?.contains(heading)).toBe(true);
    expect(within(head as HTMLElement).getByRole('button', { name: strings.devices.add }).parentElement).toBe(head);
  });
});

describe('a device name', () => {
  it('is drawn in full and wraps rather than ending in an ellipsis', () => {
    const name = rule(devicesCss, '.device-name');
    expect(name['white-space']).toBeUndefined();
    expect(name['text-overflow']).toBeUndefined();
    expect(name.overflow).toBeUndefined();
    // Inside a word only when that word alone is wider than the line.
    expect(name['overflow-wrap']).toBe('break-word');
  });

  it('breaks after "-", "_" and ".", and is read and named exactly as it came', () => {
    const named = (name: string) => ({ ...devices[0]!, device_id: `dev-${name}`, name });
    useSettings.setState({ language: 'en' });
    useDevices.setState({
      devices: [named('mac-studio-office'), named('build_box.lan'), named('Studio')],
      loaded: true,
      error: null,
    });
    useSessions.setState({ sessions: {}, loaded: true });
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    for (const [name, breaks] of [
      ['mac-studio-office', 2],
      ['build_box.lan', 2],
      ['Studio', 0],
    ] as const) {
      const open = screen.getByRole('link', { name });
      expect(open.textContent).toBe(name);
      expect(open.querySelectorAll('wbr')).toHaveLength(breaks);
    }
  });
});

describe('the conversation title', () => {
  it('takes up to two lines, then an ellipsis, beside controls that keep their width', () => {
    for (const selector of ['.chat-heading h1,\n.chat-title-text']) {
      expect(rule(chat, selector)).toMatchObject({
        display: '-webkit-box',
        '-webkit-box-orient': 'vertical',
        '-webkit-line-clamp': '2',
        overflow: 'hidden',
      });
    }
    expect(rule(chat, '.chat-heading h1')['white-space']).toBeUndefined();
    expect(rule(chat, '.chat-title-btn')['white-space']).toBeUndefined();
    expect(rule(chat, '.chat-header-actions').flex).toBe('none');
  });

  it('puts a renamable title in the part that takes the two lines', () => {
    const session = sessionFixtures[0]!;
    useSettings.setState({ language: 'en' });
    render(
      <MemoryRouter>
        <ChatHeader
          session={session}
          agent={claudeAgent}
          deviceName="mac-studio-office"
          deviceOnline
          todos={[]}
          stopping={false}
          onStop={vi.fn()}
        />
      </MemoryRouter>,
    );
    const heading = screen.getByRole('heading', { level: 1 });
    expect(heading).toHaveClass('chat-title-editable');
    expect(heading.querySelector('.chat-title-btn .chat-title-text')).toHaveTextContent(session.title);
  });
});

describe('the Sessions page', () => {
  beforeEach(() => {
    useSettings.setState({ language: 'en' });
    useDevices.setState({ devices, loaded: true, error: null });
    useSessions.setState({ sessions: {}, loaded: true, agentFilter: null, statusFilter: 'all' });
  });

  it('keeps the search field inside the page', () => {
    expect(rule(sessions, '.sessions-toolbar > *')['min-width']).toBe('0');
    expect(rule(atRule(sessions, '@media (max-width: 640px)'), '.search-field')).toMatchObject({
      'max-width': '100%',
      'flex-basis': '100%',
    });
  });

  it('draws the title and New session in that row, and the search field in the toolbar', () => {
    render(
      <MemoryRouter>
        <SessionsPage />
      </MemoryRouter>,
    );
    const head = screen.getByRole('heading', { level: 1, name: strings.sessions.title }).parentElement;
    expect(head).toHaveClass('page-head');
    expect(head?.firstElementChild).toHaveTextContent(strings.sessions.title);
    expect(within(head!).getByRole('button', { name: strings.sessions.new }).parentElement).toBe(head);
    const search = screen.getByRole('searchbox', { name: strings.sessions.searchPlaceholder });
    expect(search.closest('.search-field')?.parentElement).toHaveClass('sessions-toolbar');
  });
});

describe('a session row', () => {
  it('has a floor rather than a height, and lines that wrap rather than run past it', () => {
    const row = rule(sessions, '.session-row');
    expect(row.height).toBeUndefined();
    expect(row['min-height']).toBe('var(--row-h-three)');
    expect(rule(sessions, '.session-line')['flex-wrap']).toBe('wrap');
    // The title takes what its line leaves, so it never pushes the time onto a line of its own.
    expect(rule(sessions, '.session-title').flex).toBe('1 1 0');
    expect(rule(ui, '.agent-chip').height).toBeUndefined();
    expect(rule(ui, '.agent-chip')['min-height']).toBe('18px');
  });

  it('is the height it always was where its three lines fit', () => {
    const open = rule(sessions, '.session-open');
    const narrow = rule(atRule(sessions, '@media (max-width: 640px)'), '.session-open');
    expect(narrow.padding?.split(' ')[0]).toBe(open.padding?.split(' ')[0]);
    const padding = tokenPx(open.padding);
    const gap = Number.parseFloat(open.gap ?? '');
    const title = px('--fs-15') * Number(rule(sessions, '.session-title')['line-height']);
    const agent = Math.max(
      Number.parseFloat(rule(ui, '.agent-chip')['min-height'] ?? ''),
      px('--fs-13') * Number(rule(sessions, '.session-state')['line-height']),
    );
    const cwd = px('--fs-12') * Number(rule(sessions, '.session-cwd')['line-height']);
    expect(2 * padding + title + agent + cwd + 2 * gap).toBeLessThanOrEqual(px('--row-h-three'));
  });

  it('draws its three lines inside the part that grows, and the close action beside it', () => {
    const session = { ...sessionFixtures[0]!, archived: false };
    useSettings.setState({ language: 'en', collapsedDevices: [], archiveExpanded: [] });
    useDevices.setState({ devices, loaded: true, error: null });
    useSessions.setState({ sessions: { [keyOf(session)]: session }, loaded: true, agentFilter: null, statusFilter: 'all' });
    render(
      <MemoryRouter>
        <SessionsPage />
      </MemoryRouter>,
    );
    const open = screen.getByRole('button', { name: strings.sessions.open });
    expect(open).toHaveClass('session-open');
    expect([...open.children].map((line) => line.className)).toEqual(['session-line', 'session-line', 'session-cwd']);
    expect(open.parentElement).toHaveClass('session-row');
  });
});

describe('a device row', () => {
  it('has a floor rather than a height at every width, and a meta line that wraps', () => {
    expect(rule(devicesCss, '.device-row').height).toBeUndefined();
    expect(rule(devicesCss, '.device-row')['min-height']).toBe('var(--row-h)');
    expect(rule(atRule(devicesCss, '@media (max-width: 760px)'), '.device-row')['min-height']).toBe(
      'var(--row-h-stacked)',
    );
    expect(rule(atRule(devicesCss, '@media (max-width: 480px)'), '.device-row')['min-height']).toBe(
      'var(--row-h-stacked-tall)',
    );
    expect(rule(devicesCss, '.device-meta')['flex-wrap']).toBe('wrap');
  });
});

describe('the conversation header', () => {
  it('has no height of its own, and its chips and Stop grow from theirs', () => {
    expect(rule(chat, '.chat-header').height).toBeUndefined();
    const grows = rule(chat, '.chat-header-actions .pill,\n.chat-header-actions .btn.small');
    expect(grows.height).toBe('auto');
    expect(grows['min-height']).toBe(rule(ui, '.pill').height);
    expect(grows['min-height']).toBe(rule(ui, '.btn.small').height);
  });
});

// With the --fs-* tokens doubled at 1440x900, the sidebar's rows ran into one another and a device
// name widened the list into a sideways scroll, and "Connected apps" ran out of the Settings nav
// into the section.
describe('a sidebar row', () => {
  it('has a floor rather than a height', () => {
    const item = rule(sidebar, '.sidebar-item');
    expect(item.height).toBeUndefined();
    expect(item['min-height']).toBe('48px');
  });

  it('is the height it always was where its two lines fit', () => {
    const title = px('--fs-14') * Number(rule(sidebar, '.sidebar-title')['line-height']);
    const sub = px('--fs-12') * Number(rule(sidebar, '.sidebar-sub')['line-height']);
    const gap = Number.parseFloat(rule(sidebar, '.sidebar-item-text').gap ?? '');
    expect(title + gap + sub).toBeLessThanOrEqual(Number.parseFloat(rule(sidebar, '.sidebar-item')['min-height'] ?? ''));
  });
});

describe("a device group's header", () => {
  it('is never wider than its list, and cuts the name short with an ellipsis', () => {
    expect(rule(ui, '.group-head')['max-width']).toBe('100%');
    expect(rule(ui, '.device-head-name')).toMatchObject({
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
      'white-space': 'nowrap',
    });
  });
});

describe('the Settings nav', () => {
  const navWidth = () => rule(settingsCss, '.settings')['--settings-nav-w'];

  it('is the column beside the section', () => {
    expect(rule(settingsCss, '.settings-layout')['grid-template-columns']).toBe(
      'var(--settings-nav-w) minmax(0, var(--settings-content-max))',
    );
  });

  it('widens with the text size and is 200 px at the app\'s own', () => {
    const found = /^max\((\d+)px, calc\(var\(--fs-14\) \* (\d+(?:\.\d+)?)\)\)$/.exec(navWidth() ?? '');
    expect(found, navWidth()).not.toBeNull();
    const [floor, perPx] = [Number(found?.[1]), Number(found?.[2])];
    expect(floor).toBe(200);
    expect(px('--fs-14') * perPx).toBeLessThanOrEqual(floor);
    expect(2 * px('--fs-14') * perPx).toBeGreaterThan(floor);
  });
});
