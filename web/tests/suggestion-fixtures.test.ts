/**
 * A83 — the examples of suggested replies from `protocol/fixtures/`, decoded the way the app reads
 * them: the request, an answer with words and one without, `suggestions` in `hello` and
 * `GET /api/config`, and the account's permission, which the app never writes up from its own values.
 */
import { describe, expect, it } from 'vitest';
import type { ConfigResponse, PreferencesPatch, PreferencesResponse } from '../src/lib/api';
import type { HelloFrame, Reply, RequestParams, SuggestionResult } from '../src/protocol/frames';
import type { Preferences } from '../src/protocol/types';
import { readPreferences } from '../src/stores/preferenceFields';
import { fixturesAvailable, readFixture } from './fixtures';

/** The result of a reply that is `ok`, or a failure that names the fixture. */
function resultOf(name: string): SuggestionResult {
  const reply = readFixture<Reply<SuggestionResult>>(name);
  if (!reply.ok) throw new Error(`${name} is not an ok reply`);
  return reply.result;
}

describe.runIf(fixturesAvailable())('the fixtures of suggested replies', () => {
  it('decodes the request, which names the session alone', () => {
    const { type, id, ...params } = readFixture<RequestParams<'suggestion.get'> & { type: string; id: string }>(
      'app/suggestion.get.json',
    );
    expect(type).toBe('suggestion.get');
    expect(typeof id).toBe('string');
    expect(params).toEqual({ session_id: expect.any(String) as string });
  });

  it('decodes an answer with words, one line of at most 100 characters, and one without', () => {
    const { text, reason } = resultOf('app/reply.suggestion.get.json');
    expect(text).toMatch(/^[^/\n][^\n]{0,99}$/);
    expect(reason).toBeNull();
    expect(resultOf('app/reply.suggestion.get.none.json')).toEqual({ text: null, reason: 'none' });
  });

  it('reads whether the gateway suggests replies from hello and GET /api/config', () => {
    expect(readFixture<HelloFrame>('app/hello.json').suggestions).toEqual({ enabled: true });
    expect(readFixture<ConfigResponse>('http/config.response.json').suggestions).toEqual({ enabled: true });
  });

  it('reads the permission off the account, and keeps it out of what the app writes up', () => {
    const response = readFixture<PreferencesResponse>('http/preferences.response.json');
    const patch = readFixture<PreferencesPatch>('http/preferences.patch.request.json');
    const updated = readFixture<{ preferences: Preferences }>('app/preferences.updated.json');
    for (const preferences of [response.preferences, patch, updated.preferences]) {
      expect(typeof preferences.suggestions).toBe('boolean');
    }
    expect(readPreferences(response.preferences)).not.toHaveProperty('suggestions');
  });
});
