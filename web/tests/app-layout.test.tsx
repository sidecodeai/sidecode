/**
 * The bar over every page but a conversation and a terminal: the brand, the
 * three pages in one capsule, and who is signed in. It floats, as a
 * conversation's header does, and the page dissolves under it. jsdom lays
 * nothing out, so what makes it float is read from the stylesheet.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppLayout } from '../src/layout/AppLayout';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';

beforeEach(() => {
  useSettings.setState({ language: 'en' });
  useAuth.setState({
    status: 'signed-in',
    username: 'alice',
    role: 'admin',
    config: {
      public_origin: 'https://rc.example.com',
      stt: { enabled: false, languages: ['auto'] },
      push: { web_enabled: true, apns_enabled: true },
      version: '1.24.2',
    },
  });
  useConnection.setState({ status: 'open' });
  vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 404 })));
});

afterEach(() => {
  vi.unstubAllGlobals();
  useAuth.setState({ config: null });
});

async function openAt(path: string): Promise<HTMLElement> {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="*" element={<h1>The page</h1>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
  // The voice assistant's entry asks the gateway whether it is offered; let that settle.
  await act(async () => undefined);
  return screen.getByRole('banner');
}

const layout = readFileSync(join(process.cwd(), 'src', 'layout', 'layout.css'), 'utf8').replace(
  /\/\*[\s\S]*?\*\//g,
  '',
);

/** What `css` declares for exactly this selector. */
const rule = (selector: string, css = layout): string =>
  new RegExp(`(?:^|})\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`).exec(css)?.[1] ?? '';

/** The rules for windows no wider than `width`. */
const upTo = (width: number): string =>
  new RegExp(`@media \\(max-width: ${width}px\\) \\{([\\s\\S]*?)\\n\\}`).exec(layout)?.[1] ?? '';

describe('what the bar says', () => {
  it('names the three pages and marks the one on show', async () => {
    const bar = await openAt('/sessions');
    const nav = within(bar).getByRole('navigation', { name: strings.nav.primary });
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual([
      strings.nav.devices,
      strings.nav.sessions,
      strings.nav.settings,
    ]);
    expect(within(nav).getByRole('link', { current: 'page' })).toHaveTextContent(strings.nav.sessions);
  });

  it('leaves the address to the browser, to Settings and to the account menu', async () => {
    const bar = await openAt('/devices');
    expect(within(bar).getByText(strings.productName)).toBeInTheDocument();
    expect(bar.innerHTML).not.toContain('rc.example.com');
  });

  it('has a disc for the voice assistant only where there is one', async () => {
    const bar = await openAt('/devices');
    expect(bar.querySelector('.topbar-assistant')).toBeEmptyDOMElement();
    expect(rule('.topbar-assistant:empty')).toMatch(/display: none;/);
  });

  it('says so while the connection is being made again', async () => {
    const bar = await openAt('/devices');
    expect(within(bar).queryByText(strings.connection.reconnecting)).toBeNull();
    act(() => useConnection.setState({ status: 'reconnecting' }));
    expect(within(bar).getByText(strings.connection.reconnecting)).toBeInTheDocument();
  });
});

describe('its words on a narrow phone', () => {
  const crowded = ":root[lang='en'] .topbar:has(.live-entry)";

  it('take the room their padding had before any of them is cut short', () => {
    expect(rule('.tab', upTo(480))).toMatch(/flex: 1 1 auto;\s*padding: 0 2px;/);
  });

  it('are longer in English: beside the voice assistant the bar draws nearer the edges, then drops its mark', () => {
    expect(rule(crowded, upTo(359))).toMatch(/--side: var\(--sp-2\);\s*--side-end: var\(--sp-2\);/);
    expect(rule(crowded, upTo(343))).toMatch(/grid-template-columns: minmax\(0, 1fr\) max-content;/);
    expect(rule(`${crowded} > .brand`, upTo(343))).toMatch(/display: none;/);
    // Nothing else changes with the language.
    expect(layout.match(/\[lang=/g)).toHaveLength(3);
  });
});

describe('how it floats', () => {
  it('has the page dissolve under its controls', async () => {
    const bar = await openAt('/devices');
    expect(bar.querySelector(':scope > .edge-fade')).toHaveAttribute('data-edge', 'top');
    expect(rule('.topbar > .edge-fade')).toMatch(/z-index: -1;/);
    expect(within(bar).getByRole('navigation')).toHaveClass('glass');
  });

  it('has no body, blur or paleness of its own, which would leave its glass nothing to see through to', () => {
    expect(rule('.topbar')).not.toBe('');
    expect(rule('.topbar')).not.toMatch(/background|border|filter|opacity|mask|mix-blend/);
  });

  it('lets a press between its controls reach the page', () => {
    expect(rule('.topbar')).toMatch(/pointer-events: none;/);
    expect(rule('.tabs')).toMatch(/pointer-events: auto;/);
    expect(rule('.topbar-right')).toMatch(/pointer-events: auto;/);
  });

  it('keeps a control that takes the focus clear of it', () => {
    expect(rule(':root:has(.topbar)')).toMatch(/scroll-padding-top: calc\(var\(--chat-top\)/);
  });
});
