/**
 * A narrow window with large text: a dialog's footer puts its buttons on more lines and wraps a
 * label too long for the width inside its button, so "Agree and continue" is never cut off; the
 * top bar's tabs cut their labels short with an ellipsis rather than run under the account button
 * or widen the page; the Sessions page puts New session under its title and keeps the search field
 * inside the page; a session row, a device row and the conversation header grow with their text
 * instead of letting it run into what is next to them; so does a circle with the mark or the
 * initials in it, and what stands beside a page's title stays level with it; and so do the
 * composer's row, its field, its files and its commands, and the new-session page from its
 * sentence to the folder's branch. jsdom lays nothing out, so the rules are read from the
 * stylesheets, and where there is room they change nothing: a box that grows has the height it
 * always had as its floor, and a size in em comes to the px it always was at the app's own text
 * size.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { claudeAgent, devices, sessions as sessionFixtures } from '../mock/fixtures';
import { placementFor } from '../src/components/popoverPlacement';
import { ChatHeader } from '../src/features/chat/ChatHeader';
import { FIELD_LINE_PX, FIELD_MAX_LINES } from '../src/features/chat/fieldFit';
import { DictationConsent } from '../src/features/consent/DictationConsent';
import { DevicesPage } from '../src/features/devices/DevicesPage';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import { AppLayout } from '../src/layout/AppLayout';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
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
const terminal = stylesheet('features', 'devices', 'terminal.css');
const header = stylesheet('features', 'chat', 'header', 'header.css');
const sessionLine = stylesheet('features', 'sessions', 'sessionLine.css');
const groupHeader = stylesheet('components', 'groupHeader.css');
const settingsCss = stylesheet('features', 'settings', 'settings.css');
const agentDisc = stylesheet('components', 'agentDisc.css');
const quotaRing = stylesheet('components', 'quotaRing.css');
const timeline = stylesheet('features', 'chat', 'timeline.css');
const sidebar = stylesheet('features', 'chat', 'sidebar.css');
const composerBox = stylesheet('components', 'composerBox.css');
const composer = stylesheet('features', 'chat', 'composer.css');
const composerWord = stylesheet('features', 'chat', 'composerWord.css');
const composerFiles = stylesheet('features', 'chat', 'composerFiles.css');
const commandMenu = stylesheet('features', 'chat', 'commandMenu.css');
const upNext = stylesheet('features', 'chat', 'upNext.css');
const voice = stylesheet('features', 'voice', 'voice.css');
const fileChip = stylesheet('components', 'fileChip.css');
const hintRow = stylesheet('components', 'hintRow.css');
const startPage = stylesheet('features', 'sessions', 'start', 'start.css');
const devicePage = stylesheet('features', 'devices', 'device-page.css');
const tokens = stylesheet('styles', 'tokens.css');

/** A token's value in px, from `tokens.css`. */
function px(token: string): number {
  const found = new RegExp(`${token}:\\s*(\\d+(?:\\.\\d+)?)px;`).exec(tokens);
  expect(found, `${token} is not a px token`).not.toBeNull();
  return Number(found?.[1]);
}

/** What a length that goes by its text, `calc(20em / 13)` or `calc(1em + 25px)`, is where that is `fontSize` px. */
function emPx(length: string | undefined, fontSize: number): number {
  const found = /^calc\((\d+(?:\.\d+)?)em(?: \/ (\d+(?:\.\d+)?))?(?: ([+-]) (\d+)px)?\)$/.exec(length ?? '');
  expect(found, `${length} does not go by its text`).not.toBeNull();
  const [, ems, by = '1', sign = '+', more = '0'] = found ?? [];
  return (Number(ems) * fontSize) / Number(by) + Number(`${sign}${more}`);
}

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
    // The mark's column and the account's are never narrower than what they hold; the tabs' can be.
    expect(rule(layout, '.topbar')['grid-template-columns']).toBe(
      'minmax(max-content, 1fr) minmax(0, max-content) minmax(max-content, 1fr)',
    );
    expect(rule(atRule(layout, '@media (max-width: 480px)'), '.topbar')['grid-template-columns']).toBe(
      'max-content minmax(0, 1fr) max-content',
    );
  });

  it('grows with its text from the height of the controls beside it', () => {
    expect(rule(layout, '.tabs').height).toBeUndefined();
    expect(rule(layout, '.tabs')['min-height']).toBe('var(--bar-h)');
    expect(rule(layout, '.tab').height).toBeUndefined();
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

  /** How far under the middle of the title's line something beside it stands, with the text `larger` times its size. */
  const below = (larger: number, marginTop: string | undefined, height: number) =>
    emPx(marginTop, larger * px('--fs-14')) +
    height / 2 -
    emPx(rule(layout, '.page-head h1')['line-height'], larger * px('--fs-28')) / 2;

  it("keeps the button level with the title as both grow, and at the app's own size where it was", () => {
    const button = rule(layout, '.page-head > .btn');
    // One line of the page's text and the padding, and no less than the button always was.
    const height = (larger: number) =>
      Math.max(Number.parseFloat(button['min-height'] ?? ''), larger * px('--fs-14') * 1.5 + 2 * px('--sp-1'));
    expect(button['padding-block']).toBe('var(--sp-1)');
    expect(emPx(button['margin-top'], px('--fs-14'))).toBe(0);
    expect(below(2, button['margin-top'], height(2))).toBe(below(1, button['margin-top'], height(1)));
  });

  it("keeps the way back beside a device's name level with it too", () => {
    const back = rule(devicePage, '.device-page-head > .disc-btn')['margin-top'];
    expect(emPx(back, px('--fs-14'))).toBe(0);
    expect(below(2, back, px('--bar-h'))).toBe(below(1, back, px('--bar-h')));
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

// With the text at twice its size the marks filled their rings and the initials reached the edge of their circle.
describe("an agent's disc", () => {
  it.each([
    ['.agent-disc', 44],
    [".agent-disc[data-size='title']", 32],
    [".agent-disc[data-size='line']", 22],
  ])('%s is %i px, and leaves a larger mark the room it had', (selector, own) => {
    const { '--d': disc, 'font-size': size } = rule(agentDisc, selector);
    // The mark is as wide as its text is large.
    const mark = Number.parseFloat(size ?? '');
    expect(emPx(disc, mark)).toBe(own);
    expect(emPx(disc, 2 * mark) - 2 * mark).toBeGreaterThanOrEqual(own - mark);
  });

  it('is as tall as the line it stands in at the end of the transcript', () => {
    const line = rule(timeline, '.status-line');
    const disc = rule(agentDisc, ".agent-disc[data-size='line']");
    expect(disc['font-size']).toBe(line['font-size']);
    const [size, height] = [line['font-size'], line['line-height']].map((value) => Number.parseFloat(value ?? ''));
    // A browser that enlarges the text alone takes a line height in px along.
    for (const larger of [1, 2]) expect(emPx(disc['--d'], larger * (size ?? NaN))).toBe(larger * (height ?? NaN));
  });

  it("grows around a computer's mark as well, which is an em square like an agent's", () => {
    const { '--d': disc } = rule(devicesCss, ".device-disc[data-size='row']");
    const glyph = rule(devicesCss, '.device-glyph');
    expect(glyph).toMatchObject({ width: '1em', height: '1em', 'font-size': '20px' });
    const em = Number.parseFloat(rule(agentDisc, '.agent-disc')['font-size'] ?? '');
    expect(emPx(disc, em)).toBe(48);
    expect(emPx(disc, 2 * em)).toBe(48 + em);
  });
});

describe("an account's quota ring", () => {
  it('keeps its size in the bar it stands in, and so does the mark in it', () => {
    expect(rule(quotaRing, '.quota-ring')).toMatchObject({ width: '30px', height: '30px', '--mark': '12.5px' });
    expect(rule(quotaRing, ".quota-ring[data-arcs='2']")['--mark']).toBe('11px');
    expect(rule(quotaRing, '.quota-ring > .agent-logo')).toEqual({ width: 'var(--mark)', height: 'var(--mark)' });
  });
});

describe("an account's initials", () => {
  const circle = rule(layout, '.avatar');

  it.each([
    ['in the bars', circle, '--fs-12', 36],
    ['over its settings', rule(settingsCss, '.settings-identity .avatar'), '--fs-16', 44],
  ])('%s have the same room around them however large they are', (_, { width, height, ...text }, token, own) => {
    expect(text['font-size']).toBe(`var(${token})`);
    expect(height).toBe(width);
    expect(emPx(width, px(token))).toBe(own);
    // Two capitals are about an em and a half wide.
    expect(emPx(width, 2 * px(token)) - 1.5 * 2 * px(token)).toBe(own - 1.5 * px(token));
  });

  it('leave the role beside them whole on its line, and the host is what gives way', () => {
    expect(rule(settingsCss, '.settings-identity-role').flex).toBe('none');
    expect(rule(settingsCss, '.settings-identity-host')['min-width']).toBe('0');
  });

  it("have the sidebar's bar built around their circle, open and folded", () => {
    const account = (larger: number) => emPx(rule(sidebar, '.sidebar')['--account'], larger * px('--fs-14'));
    for (const larger of [1, 2]) expect(account(larger)).toBe(emPx(circle.width, larger * px('--fs-12')));

    expect(rule(sidebar, '.sidebar-search')).toMatchObject({
      '--c': 'calc(var(--account) / 2 + 4px)',
      height: 'calc(var(--account) + 8px)',
      'padding-right': 'calc(var(--account) + 12px)',
    });
    // The last row comes to rest clear of the bar.
    expect(rule(sidebar, '.sidebar-list').padding).toBe('70px var(--sp-2) calc(var(--account) + 38px)');
    // The rail has no more room than it always had: 4 px of glass around the circle stay inside it.
    expect(account(2) + 8).toBeLessThanOrEqual(px('--sidebar-rail-w'));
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
  it('is cut short with an ellipsis, beside sides that are never narrower than what they hold', () => {
    expect(rule(header, '.chat-header')['grid-template-columns']).toBe(
      'minmax(max-content, 1fr) minmax(0, auto) minmax(max-content, 1fr)',
    );
    expect(rule(header, '.chat-title')).toMatchObject({ 'min-width': '0', 'white-space': 'nowrap' });
    expect(rule(header, '.chat-title-words')['min-width']).toBe('0');
    expect(rule(header, '.chat-title-btn')['max-width']).toBe('100%');
    expect(rule(header, '.chat-title-text,\n.chat-title-place')).toEqual({
      display: 'block',
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
    });
  });

  it('puts a renamable title in the part that is cut short', () => {
    const session = sessionFixtures[0]!;
    useSettings.setState({ language: 'en' });
    render(
      <MemoryRouter>
        <ChatHeader session={session} agent={claudeAgent} device={devices[0]!} todos={[]} />
      </MemoryRouter>,
    );
    const heading = screen.getByRole('heading', { level: 1 });
    expect(heading.querySelector('.chat-title-btn .chat-title-text')).toHaveTextContent(session.title);
  });
});

describe('the Sessions page', () => {
  beforeEach(() => {
    useSettings.setState({ language: 'en' });
    useDevices.setState({ devices, loaded: true, error: null });
    useSessions.setState({ sessions: {}, loaded: true, agentFilter: null, statusFilter: 'all' });
  });

  it('keeps the search and the filters inside the page', () => {
    // Beside the search it is the device's name, of any length, that is cut short.
    expect(rule(sessions, '.sessions-toolbar')['grid-template-columns']).toBe('minmax(200px, 1fr) minmax(0, auto)');
    expect(rule(sessions, '.sessions-filter:last-child')['min-width']).toBe('0');
    expect(rule(sessions, '.sessions-word-text')['text-overflow']).toBe('ellipsis');
    // On a phone the filters have a line of their own, and more than one if they need it.
    const narrow = atRule(sessions, '@media (max-width: 640px)');
    expect(rule(narrow, '.sessions-toolbar')['grid-template-columns']).toBe('minmax(0, 1fr)');
    expect(rule(narrow, '.sessions-filters')['flex-wrap']).toBe('wrap');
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
    expect(search.closest('.sessions-search')?.parentElement).toHaveClass('sessions-toolbar');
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

describe("the terminal's header", () => {
  it('has the floors and the grid of the conversation header', () => {
    expect(rule(terminal, '.terminal-head').height).toBeUndefined();
    expect(rule(terminal, '.terminal-head')['grid-template-columns']).toBe(
      rule(header, '.chat-header')['grid-template-columns'],
    );
    for (const [selector, floor] of [
      ['.terminal-title', 'var(--title-h)'],
      ['.terminal-actions', 'var(--bar-h)'],
      ['.terminal-close', '32px'],
    ] as const) {
      expect(rule(terminal, selector).height).toBeUndefined();
      expect(rule(terminal, selector)['min-height']).toBe(floor);
    }
  });

  it('wraps the state and its action rather than cutting them', () => {
    expect(rule(terminal, '.terminal-status')['flex-wrap']).toBe('wrap');
  });
});

describe('the conversation header', () => {
  it('has floors rather than heights, its two capsules and the cells in one of them alike', () => {
    expect(rule(header, '.chat-header').height).toBeUndefined();
    for (const [selector, floor] of [
      ['.chat-title', 'var(--title-h)'],
      ['.chat-capsule', 'var(--bar-h)'],
      ['.chat-cell', '32px'],
    ] as const) {
      expect(rule(header, selector).height).toBeUndefined();
      expect(rule(header, selector)['min-height']).toBe(floor);
    }
  });

  it('is the height it always was where the title\'s two lines fit', () => {
    const lines =
      px('--fs-14') * Number(rule(header, '.chat-title h1')['line-height']) +
      px('--fs-12') * Number(rule(header, '.chat-title-place')['line-height']);
    expect(lines).toBeLessThanOrEqual(px('--title-h'));
  });
});

// With the --fs-* tokens doubled at 1440x900, the sidebar's rows ran into one another and a device
// name widened the list into a sideways scroll, and "Connected apps" ran out of the Settings nav
// into the section.
describe('a session row', () => {
  it('has a floor rather than a height', () => {
    const item = rule(sessionLine, '.session-item-open');
    expect(item.height).toBeUndefined();
    expect(item['min-height']).toBe('var(--row-h)');
  });

  it('is the height every row has where its two lines fit', () => {
    const names = rule(sessionLine, '.session-item-names');
    const title = emPx(names['line-height'], Number.parseFloat(names['font-size'] ?? ''));
    const said = emPx(rule(sessionLine, '.session-item-now')['line-height'], px('--fs-13'));
    const gap = Number.parseFloat(rule(sessionLine, '.session-item-lines').gap ?? '');
    const padding = 2 * px('--sp-2');
    expect(title + gap + said + padding).toBeLessThanOrEqual(px('--row-h'));
  });

  it("shows one line of names however large they are, and cuts the title short, never the time", () => {
    const names = rule(sessionLine, '.session-item-names');
    expect(names['max-height']).toBe(names['line-height']);
    expect(rule(sessionLine, '.session-item-title')).toMatchObject({
      'max-width': '100%',
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
    });
    expect(rule(sessionLine, '.session-item-time').flex).toBe('none');
  });

  it("keeps its buttons on the title's line, which grows with the text", () => {
    const names = rule(sessionLine, '.session-item-names');
    const title = emPx(names['line-height'], Number.parseFloat(names['font-size'] ?? ''));
    const button = rule(sessionLine, '.session-item > .icon-btn');
    // From the row's middle: half the gap between its lines, half the title's, half the button.
    const above = /^calc\(50% - 0\.5px - (\d+)em \/ (\d+) - 14px\)$/.exec(button.top ?? '');
    expect(above, button.top).not.toBeNull();
    expect(button['font-size']).toBe('var(--fs-13)');
    expect((Number(above?.[1]) * px('--fs-13')) / Number(above?.[2])).toBe(title / 2);
    expect(rule(ui, '.icon-btn').height).toBe('28px');
  });
});

describe("a device group's header", () => {
  it('is never wider than its list, and cuts the name short with an ellipsis', () => {
    const head = rule(groupHeader, '.group-head');
    expect(head.width).toBe('100%');
    expect(head.height).toBeUndefined();
    expect(rule(groupHeader, '.device-head-name')).toMatchObject({
      'min-width': '0',
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
      'white-space': 'nowrap',
    });
  });
});

// With the text at twice its size the permission mode and the model were cut through the middle, so
// were the commands, a message of eight lines showed four, and "Transcribing…" ran out of the bar.
describe('the composer', () => {
  const word = rule(composerWord, '.composer-word.pill,\n.composer-word.readonly');
  const line = rule(composerWord, '.composer-word-text');
  const command = rule(commandMenu, '.command-list');
  const above = rule(composerBox, '.composer-box-above');
  const phone = atRule(composerWord, '@media (max-width: 640px)');

  it.each([
    ['a word of its row', word.height, 28],
    ['a file', rule(composerFiles, '.composer-file').height, 30],
    ['a command', command['--row'], 34],
  ])('gives %s its whole line, with the room around it that it always had', (_, height, own) => {
    // The three are set in 13 px, and so is a line of 20.
    expect([word['font-size'], above['font-size'], command['font-size']]).toEqual(['13px', '13px', 'var(--fs-13)']);
    const [text, room] = [px('--fs-13'), own - 20];
    for (const larger of [1, 2]) {
      expect(emPx(line.height, larger * text)).toBe(larger * 20);
      expect(emPx(height, larger * text)).toBe(larger * 20 + room);
    }
  });

  // With only the text enlarged Firefox takes the px in a `line-height` along, and in no other length:
  // a command whose line was as tall as its row stood 7 px too low in it.
  it('has the height of its lines in em alone', () => {
    const row = rule(commandMenu, '.command-row');
    expect([line['line-height'], row['line-height']]).toEqual([line.height, line.height]);
    expect(row).toMatchObject({ height: 'var(--row)', padding: '7px 10px' });
  });

  it("cuts a command's argument short before it leaves the row", () => {
    const argument = rule(commandMenu, '.command-arg');
    expect(argument).toMatchObject({ overflow: 'hidden', 'text-overflow': 'ellipsis', 'white-space': 'nowrap' });
    expect(argument.flex).toBeUndefined();
  });

  it('cuts no word along its middle, and keeps room for a pointer and for a finger', () => {
    expect(word['min-height']).toBe('28px');
    expect(rule(atRule(composerWord, '@media (pointer: coarse)'), '.composer-word.pill')).toEqual({
      'min-height': 'var(--bar-h)',
    });
    for (const [selector, floor] of [
      ['.composer-cancel', '36px'],
      ['.composer-takeover', 'var(--bar-h)'],
    ] as const) {
      expect(rule(composer, selector).height).toBeUndefined();
      expect(rule(composer, selector)['min-height']).toBe(floor);
    }
  });

  it('is as tall as its words, and still places their lists by the glass', () => {
    // What a list is placed by reaches out of the row with its padding and takes that back again.
    const anchor = rule(composerWord, '.composer-anchor');
    expect(anchor.height).toBeUndefined();
    expect(anchor).toMatchObject({
      'align-self': 'stretch',
      margin: 'calc(-4px - var(--rise, 0px)) 0 -4px',
      padding: 'calc(4px + var(--rise, 0px)) 0 4px',
    });
    expect(rule(composerBox, '.composer-box').padding).toBe('4px');
    expect(rule(composer, '.composer > .composer-box-options,\n.composer > .composer-box-trail')).toEqual({
      'align-self': 'stretch',
    });
  });

  it('shows eight lines of a message, on a phone as well', () => {
    const field = rule(composer, '.composer-input');
    expect(field).toMatchObject({
      height: 'var(--line)',
      'max-height': `min(${FIELD_MAX_LINES} * var(--line), 40dvh)`,
      'line-height': 'var(--line)',
    });
    for (const input of [field, rule(atRule(composer, '@media (max-width: 640px)'), '.composer-input')]) {
      const size = Number.parseFloat(input['font-size'] ?? '');
      for (const larger of [1, 2]) expect(emPx(input['--line'], larger * size)).toBe(larger * FIELD_LINE_PX);
    }
  });

  it('gives nothing of a word away before the word that goes first is as short as it gets', () => {
    // The shares go by weight: of 300 px too few, less than the least a browser draws.
    const wide = rule(composerWord, '.composer-word-root.yields,\n.composer-word.yields');
    const narrow = rule(phone, '.composer-word-root,\n  .composer-word.readonly');
    for (const first of [wide, narrow]) expect(300 / Number(first['flex-shrink'])).toBeLessThan(1 / 64);
  });

  it("has room for both of its words on an iPhone, beside a draft's “⋯” and the microphone", () => {
    const num = (length: string | undefined) => Number.parseFloat(length ?? '');
    const around = (icon: string, button: string) =>
      (num(rule(composerBox, button).width) - num(rule(composerBox, `${icon} > .icon-btn > svg`).width)) / 2;
    const plus = '.composer-box-lead > .icon-btn,\n.composer-box-trail > .icon-btn';
    const small = '.composer-box-trail > .icon-btn';

    // What the words may take of a button at either side is no more than the blank around its icon.
    const lead = num(
      rule(phone, '.composer > .composer-box-lead:not(:empty) ~ .composer-box-options:not(:has(.up-next-word))')[
        '--under-lead'
      ],
    );
    const trail = num(
      rule(phone, '.composer > .composer-box-options:has(+ .composer-box-trail > :is(.icon-btn, .composer-anchor):first-child)')[
        '--under-trail'
      ],
    );
    expect(lead).toBeLessThanOrEqual(around('.composer-box-lead', plus));
    expect(trail).toBeLessThanOrEqual(around('.composer-box-trail', small));

    const box = 390 - 2 * px('--sp-4') - 2 * num(rule(composerBox, '.composer-box').padding);
    const buttons = num(rule(composerBox, plus).width) + 2 * num(rule(composerBox, small).width) + px('--bar-h');
    const between = box - buttons - 2 * num(rule(composerBox, '.composer-box-trail').gap);
    const pads = 4 * num(rule(phone, '.composer-word.pill,\n  .composer-word.readonly').padding?.split(' ')[1]);
    // “Auto-accept edits” and “Sonnet 5.6” in Inter, which is wider than an iPhone's own face.
    expect(between + lead + trail - pads).toBeGreaterThanOrEqual(111.33 + 68.78);
  });

  it('gives away the blank at the ends of its row before a word, and nothing that can be pressed', () => {
    const blank = rule(
      phone,
      '.composer:not(.dictating) > .composer-box-options::before,\n  .composer:not(.dictating) > .composer-box-options::after',
    );
    const word = rule(phone, '.composer-word-root,\n  .composer-word.readonly');
    expect(Number(blank.flex?.split(' ')[1]) / Number(word['flex-shrink'])).toBeGreaterThanOrEqual(1_000_000);
    expect(
      rule(
        phone,
        '.composer > .composer-box-lead > .icon-btn,\n  .composer > .composer-box-trail > :is(.icon-btn, .composer-anchor):first-child',
      ),
    ).toEqual({ position: 'relative', 'z-index': '1' });
  });

  it('shows how many messages wait as a number alone in a bar as narrow as the smallest phones make it', () => {
    expect(rule(composer, '.composer-bar').container).toBe('composer-bar / inline-size');
    const query = /@container composer-bar \(max-width: ([\d.]+)em\)/.exec(upNext);
    expect(rule(atRule(upNext, query?.[0] ?? ''), '.up-next-word').display).toBe('none');
    // The bar in a window of 380 px, and not in one a pixel wider.
    const bar = (width: number) => width - 2 * px('--sp-4');
    const widest = Number(query?.[1]) * px('--fs-14');
    expect(widest).toBeGreaterThanOrEqual(bar(380));
    expect(widest).toBeLessThan(bar(381));
  });

  it('keeps the word of a finished dictation inside the row', () => {
    expect(rule(voice, '.voice-meter')).toMatchObject({ 'container-type': 'inline-size', padding: '0 9px' });
    expect(rule(voice, '.voice-busy')).toMatchObject({
      'max-width': 'calc(100cqi + 13px)',
      overflow: 'hidden',
      'text-overflow': 'ellipsis',
    });
  });
});

describe("a file's badge", () => {
  it.each([
    ['three letters', '.file-badge', 8],
    ['a longer kind', '.file-badge[data-long]', 6.5],
  ])('grows with %s from the size it always was', (_, selector, letters) => {
    const badge = rule(fileChip, selector);
    expect(badge['font-size']).toBe(`${letters}px`);
    for (const larger of [1, 2]) expect(emPx(badge['--px'], larger * letters)).toBe(larger);
    expect(rule(fileChip, '.file-badge')).toMatchObject({
      width: 'calc(18 * var(--px))',
      height: 'calc(18 * var(--px))',
      'border-radius': 'calc(5.5 * var(--px))',
    });
  });
});

describe('the new-session page', () => {
  const agent = rule(startPage, '.start-agent');
  const field = rule(startPage, '.start-path-field');
  const word = rule(startPage, '.start-word.pill');

  /** What is said for a box narrower than so many of its own letters, and how many. */
  const narrower = (name: string): [string, number] => {
    const [header = '', letters] = new RegExp(`@container ${name} \\(max-width: ([\\d.]+)em\\)`).exec(startPage) ?? [];
    return [atRule(startPage, header), Number(letters)];
  };
  const [sentence, sentenceLetters] = narrower('start-sentence');
  const [folders, folderLetters] = narrower('start-folders');

  it('gives a name, the path being typed and an agent their whole line, and the room around it', () => {
    const size = Number.parseFloat(agent['font-size'] ?? '');
    for (const larger of [1, 2]) {
      const text = larger * px('--fs-14');
      expect(emPx(word.height, text)).toBe(larger * 22);
      expect(emPx(field.height, text)).toBe(larger * 20 + 18);
      // An agent's pill goes by its mark, which is 17 px.
      for (const pill of [agent, rule(startPage, '.start-add')]) {
        expect(emPx(pill['--h'], larger * size)).toBe(larger * 17 + 23);
      }
    }
    expect(emPx(agent['--h'], size)).toBe(px('--bar-h'));
  });

  it('puts what does not fit beside an agent under it, inside its pill', () => {
    expect(agent).toMatchObject({ 'flex-wrap': 'wrap', 'max-width': '100%', 'min-height': 'var(--h)' });
    expect(agent.height).toBeUndefined();
  });

  it('writes the names in its sentence and the paths in its panel on more lines, with larger text alone', () => {
    expect(rule(startPage, '.start-sentence').container).toBe('start-sentence / inline-size');
    expect(rule(startPage, '.start-folders')).toEqual({
      container: 'start-folders / inline-size',
      width: 'min(344px, calc(100vw - 48px))',
    });
    expect(rule(sentence, '.start-half')['flex-wrap']).toBe('wrap');
    expect(rule(folders, '.menu-item.start-folder')['flex-wrap']).toBe('wrap');
    expect(rule(folders, '.start-folder > .menu-label')['flex-basis']).toBe('100%');

    // At the app's own size not even in a window of 320 px, and at twice that on every phone.
    const own = px('--fs-14');
    expect(sentenceLetters * own).toBeLessThan(320 - 2 * px('--sp-4'));
    expect(folderLetters * own).toBeLessThan(320 - 48);
    expect(sentenceLetters * 2 * own).toBeGreaterThan(430 - 2 * px('--sp-4'));
    expect(folderLetters * 2 * own).toBeGreaterThan(344);
  });

  it('keeps the whole of that panel in the window, wherever the sentence stands', () => {
    const list = /^clamp\(6em, 50dvh - (\d+)em \/ 14 - (\d+)px, 320px\)$/.exec(
      rule(folders, '.start-folders > .menu')['max-height'] ?? '',
    );
    const text = 2 * px('--fs-14');
    const height = emPx(word.height, text);
    // The panel's padding, the field and what is under it, and the last row on one line.
    const rest = 2 * 8 + emPx(field.height, text) + Number.parseFloat(field['margin-bottom'] ?? '') + 2 * 20 + 12;
    for (const view of [700, 844, 900]) {
      const panel = rest + view / 2 - (Number(list?.[1]) * text) / 14 - Number(list?.[2]);
      for (let top = 0; top + height <= view; top += 10) {
        const trigger = { left: 24, right: 200, top, bottom: top + height } as DOMRect;
        const at = placementFor(trigger, { width: 358, height: panel }, { width: 390, height: view }, 'start', 'bottom');
        expect((at.top ?? at.bottom ?? 0) + panel).toBeLessThanOrEqual(view);
      }
    }
  });

  it("cuts a folder's name short only once nothing is left of where that is", () => {
    const [, share] = rule(startPage, '.start-parent').flex?.split(' ') ?? [];
    expect(300 / Number(share)).toBeLessThan(1 / 64);
  });

  it("says a folder's branch whole, on more lines where one is too narrow for it", () => {
    expect(rule(startPage, ".start-state > [role='status']")['min-width']).toBe('0');
    expect(rule(startPage, '.start-state .hint-words')).toEqual({
      display: 'block',
      'overflow-wrap': 'anywhere',
      'white-space': 'normal',
    });
    // On one line it is as tall as such a row is anywhere.
    const row = rule(startPage, '.start-under .hint-row');
    const own = rule(hintRow, '.hint-row');
    expect(row.height).toBe('auto');
    const [pad = 0, line, whole] = [row['padding-block'], own['line-height'], own.height].map((length) =>
      Number.parseFloat(length ?? ''),
    );
    expect(2 * pad + Number(line)).toBe(whole);
  });
});

describe('the Settings nav', () => {
  const navWidth = () => rule(settingsCss, '.settings')['--settings-nav-w'];

  it('is the column beside the section', () => {
    expect(rule(settingsCss, '.settings-layout')['grid-template-columns']).toBe(
      'var(--settings-nav-w) minmax(0, var(--settings-content-max))',
    );
  });

  // In em: a browser that enlarges the text alone leaves the px of a token as they are.
  it("widens with the text size and is 200 px at the app's own", () => {
    const found = /^max\((\d+)px, (\d+)em\)$/.exec(navWidth() ?? '');
    expect(found, navWidth()).not.toBeNull();
    const [floor, ems] = [Number(found?.[1]), Number(found?.[2])];
    expect(floor).toBe(200);
    expect(ems * px('--fs-14')).toBeLessThanOrEqual(floor);
    expect(ems * 2 * px('--fs-14')).toBeGreaterThan(floor);
  });

  it("has a narrow window's way back level with the middle of the title at any text size", () => {
    const narrow = atRule(settingsCss, '@media (max-width: 760px)');
    const back = rule(narrow, '.settings-back.disc-btn')['margin-top'];
    const title = rule(narrow, '.settings-section-title')['line-height'];
    for (const larger of [1, 2]) {
      const middle = emPx(back, larger * px('--fs-14')) + px('--bar-h') / 2;
      expect(middle).toBe(emPx(title, larger * px('--fs-28')) / 2);
    }
  });
});
