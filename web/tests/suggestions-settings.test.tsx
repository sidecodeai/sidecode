/**
 * A83 — the Suggested replies row of Settings › General › Reading, behind the
 * task board's and by its rules (`AccountPermissionRow.tsx`): the disclosure in
 * the protocol's words and order before anything is written, turning off at once
 * and always, the switch shut where the gateway has no model for it and no row
 * where it is too old to say. The value is the account's, and never written up
 * from this browser.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { usePreferences } from '../src/stores/preferences';
import { patchFor, SYNCED_KEYS } from '../src/stores/preferenceFields';
import { setPreferencesHeld } from '../src/stores/preferenceWrite';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import type { Preferences } from '../src/protocol/types';
import { renderSettings, rowTitles } from './settingsScreen';

const s = strings.settings;
const c = s.suggestionsConsent;
const { agree, notNow } = strings.consent;

/** Every `PATCH /api/preferences` body, in the order sent. */
const writes: Record<string, unknown>[] = [];

const json = (body: unknown): Response =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

const holding = (preferences: Preferences) => usePreferences.setState({ preferences });

beforeEach(() => {
  writes.length = 0;
  useSettings.setState({ language: 'en' });
  useAuth.setState({ status: 'signed-in', username: 'dev', role: 'admin' });
  useConnection.setState({ board: { enabled: true }, suggestions: { enabled: true } });
  holding({ resume_after_limit: false });
  setPreferencesHeld(true);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = new URL(String(input), 'http://gateway.test').pathname;
      if (path !== '/api/preferences' || init?.method !== 'PATCH') return json({});
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      writes.push(body);
      return json({ preferences: { ...usePreferences.getState().preferences, ...body } });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  setPreferencesHeld(false);
  useConnection.setState({ board: null, suggestions: null, helloAt: null });
  usePreferences.setState({ preferences: undefined });
});

const toggle = () => screen.getByRole('switch', { name: s.suggestions });
const row = () => toggle().closest('.settings-row') as HTMLElement;
const readingRows = () => rowTitles(document.querySelector('.settings-group') as HTMLElement);
const page = () => screen.getByRole('dialog', { name: c.title });

function openSettings() {
  renderSettings('/settings/general');
  return userEvent.setup();
}

describe('the Suggested replies row', () => {
  it('closes Reading, behind the task board, with the sentence that says what it sends', () => {
    openSettings();

    expect(readingRows()).toEqual([s.language, s.timelineDetail, s.taskBoard, s.suggestions]);
    expect(within(row()).getByText(s.suggestionsNote(null))).toBeInTheDocument();
    expect(toggle()).toHaveAttribute('aria-checked', 'false');
    expect(toggle()).toBeEnabled();
  });

  it('is not drawn on a gateway too old to suggest replies', () => {
    useConnection.setState({ suggestions: null });
    openSettings();

    expect(readingRows()).toEqual([s.language, s.timelineDetail, s.taskBoard]);
  });

  it('cannot be turned on without a model, and says so, but can still be turned off', async () => {
    useConnection.setState({ suggestions: { enabled: false } });
    holding({ resume_after_limit: false, suggestions: true });
    const user = openSettings();

    expect(within(row()).getByText(s.suggestionsUnsupported)).toBeInTheDocument();
    expect(toggle()).toBeEnabled();
    await user.click(toggle());

    await waitFor(() => expect(toggle()).toHaveAttribute('aria-checked', 'false'));
    expect(writes).toEqual([{ suggestions: false }]);
    expect(toggle()).toBeDisabled();
  });
});

describe('the page before it is turned on', () => {
  it('says what is sent and to whom in the protocol’s order, and Not now writes nothing', async () => {
    useConnection.setState({ helloAt: 1, suggestions: { enabled: true, provider_name: 'Example AI' } });
    const user = openSettings();
    expect(within(row()).getByText(s.suggestionsNote('Example AI'))).toBeInTheDocument();

    await user.click(toggle());

    expect(within(page()).getByText(c.lead)).toBeInTheDocument();
    const points = within(page()).getAllByRole('listitem').map((li) => li.textContent);
    expect(points).toEqual([c.sends('Example AI'), c.yours, c.caution]);
    expect(within(page()).getByText(c.account)).toBeInTheDocument();
    await user.click(within(page()).getByRole('button', { name: notNow }));
    expect(writes).toEqual([]);
    expect(toggle()).toHaveAttribute('aria-checked', 'false');
  });

  it('writes suggestions: true on Agree and continue, and is on once the gateway answers', async () => {
    const user = openSettings();
    await user.click(toggle());
    await user.click(screen.getByRole('button', { name: agree }));

    await waitFor(() => expect(toggle()).toHaveAttribute('aria-checked', 'true'));
    expect(writes).toEqual([{ suggestions: true }]);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('the account’s value', () => {
  it('is never among the fields this app writes up from its own values', () => {
    expect(SYNCED_KEYS).not.toContain('suggestions');
    expect(patchFor(SYNCED_KEYS, useSettings.getState())).not.toHaveProperty('suggestions');
  });
});
