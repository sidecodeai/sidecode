/**
 * The voice assistant's way in from a conversation: an item of the menu "…" opens, and while a call
 * is on a button in the capsule beside it too, which says who is speaking. Both open the panel, on
 * the page as everywhere else, and what the panel asks for is drawn over it.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { ChatHeader } from '../../src/features/chat/ChatHeader';
import { Sidebar } from '../../src/features/chat/Sidebar';
import { forgetConsents } from '../../src/stores/aiConsent';
import { useSettings } from '../../src/stores/settings';
import { strings } from '../../src/strings';
import { claudeAgent, devices, sessions } from '../../mock/fixtures';
import { READY, type FakeWebSocket } from './audioFakes';
import { Host } from './Host';
import { afterLive, beforeLive, context, dial, en, endCall, gatewaySays } from './harness';

beforeEach(() => {
  beforeLive();
});

afterEach(afterLive);

const more = (): HTMLElement => screen.getByRole('button', { name: strings.bar.more });
const inCall = (): HTMLElement | null => screen.queryByRole('button', { name: en.openInCall });
const panel = (): HTMLElement | null => screen.queryByRole('dialog', { name: en.title });
const item = (): HTMLElement | null =>
  within(screen.getByRole('menu')).queryByRole('menuitem', { name: strings.bar.assistant });

async function openHeader() {
  render(
    <MemoryRouter>
      <Host />
      <ChatHeader session={sessions[0]!} agent={claudeAgent} device={devices[0]!} todos={[]} />
    </MemoryRouter>,
  );
  await act(async () => undefined);
  return userEvent.setup();
}

async function openPanel() {
  const user = await openHeader();
  await user.click(more());
  await user.click(item()!);
  return user;
}

async function goLive(): Promise<FakeWebSocket> {
  const ws = await dial();
  ws.open();
  act(() => ws.serverSend(READY));
  await screen.findByRole('button', { name: en.hangUp });
  await waitFor(() => expect(context().worklets).toHaveLength(1));
  return ws;
}

describe('with no call on', () => {
  it('is an item of the menu and nothing in the capsule', async () => {
    const user = await openHeader();
    expect(screen.queryByRole('button', { name: en.open })).toBeNull();

    await user.click(more());

    expect(item()).toBeInTheDocument();
  });

  it('is nowhere on a gateway that does not offer it', async () => {
    gatewaySays({ enabled: false });
    const user = await openHeader();

    await user.click(more());

    expect(item()).toBeNull();
  });

  it('opens the panel in place of the menu, with focus in it, and back on "…" when it closes', async () => {
    const user = await openPanel();
    expect(screen.queryByRole('menu')).toBeNull();
    expect(panel()).toHaveFocus();
    expect(panel()!.closest('.chat-header')).toBeNull();

    await user.keyboard('{Escape}');
    expect(panel()).toBeNull();
    expect(more()).toHaveFocus();
  });

  it('gives way to what the capsule opens next', async () => {
    const user = await openPanel();

    await user.click(more());

    expect(panel()).toBeNull();
    expect(screen.getByRole('menu')).toBeInTheDocument();
  });

  it('leaves the page the shortcut that folds the sidebar, which a menu does not', async () => {
    useSettings.setState({ sidebarCollapsed: false });
    render(
      <MemoryRouter>
        <Sidebar activeKey={null} deviceId={null} onNewSession={() => undefined} />
      </MemoryRouter>,
    );
    const user = await openPanel();
    const folded = (): boolean => useSettings.getState().sidebarCollapsed;
    // jsdom names no platform, so the shortcut is Ctrl's; it is pressed wherever focus is.
    const press = () => fireEvent.keyDown(document.activeElement!, { key: '.', ctrlKey: true });
    expect(panel()).toHaveFocus();

    press();
    expect(folded()).toBe(true);
    press();
    expect(folded()).toBe(false);

    await user.click(more());
    expect(screen.getByRole('menu')).toBeInTheDocument();
    press();
    expect(folded()).toBe(false);
  });

  it('asks for the permission over the panel, where Escape is not the panel’s', async () => {
    forgetConsents('admin');
    const user = await openPanel();
    await user.click(within(panel()!).getByRole('button', { name: en.start }));

    const asked = await waitFor(() => {
      const found = screen.getAllByRole('dialog').find((dialog) => dialog !== panel());
      if (!found) throw new Error('no permission asked for');
      return found;
    });
    expect(panel()!.contains(asked)).toBe(false);
    // Whichever of the two is later on the body: a dialog is at the popovers' own level.
    const css = readFileSync(join(process.cwd(), 'src', 'features', 'live', 'live.css'), 'utf8');
    expect(/\n\.popover-panel\.live-panel \{[^}]*\}/.exec(css)?.[0]).toContain(
      'z-index: calc(var(--z-popover) - 1);',
    );

    await user.keyboard('{Escape}');
    expect(asked).not.toBeInTheDocument();
    expect(panel()).toBeInTheDocument();
  });
});

describe('while a call is on', () => {
  it('stands in the capsule, says who is speaking, and leaves with the call', async () => {
    const user = await openPanel();
    const ws = await goLive();
    await user.keyboard('{Escape}');

    // The panel is closed, not the call: its own button has the focus now.
    expect(ws.closedWith).toBeNull();
    expect(inCall()).toHaveFocus();
    expect(inCall()!.closest('.chat-capsule')).toBe(more().closest('.chat-capsule'));
    act(() => ws.serverSend({ type: 'state', speaker: 'assistant' }));
    expect(inCall()!.querySelector('.live-dot')).toHaveAttribute('data-speaker', 'assistant');

    await user.click(inCall()!);
    expect(within(panel()!).getByRole('button', { name: en.hangUp })).toBeInTheDocument();
    await user.click(inCall()!);
    expect(panel()).toBeNull();

    endCall(ws, 'idle');
    expect(inCall()).toBeNull();
  });

  it('hands focus on to "…" when the call ends by itself under it', async () => {
    const user = await openPanel();
    const ws = await goLive();
    await user.keyboard('{Escape}');
    expect(inCall()).toHaveFocus();

    endCall(ws, 'idle');

    expect(more()).toHaveFocus();
  });

  it('brings a draft up in place of the menu, and leaves focus where the menu gave it back', async () => {
    const user = await openPanel();
    const ws = await goLive();
    await user.click(more());
    expect(panel()).toBeNull();

    act(() =>
      ws.serverSend({ type: 'draft', draft: { id: 'd1', session: 'Billing', text: 'Skip the migration tests' } }),
    );

    expect(screen.queryByRole('menu')).toBeNull();
    expect(within(panel()!).getByText('Skip the migration tests')).toBeInTheDocument();
    expect(more()).toHaveFocus();
  });
});
