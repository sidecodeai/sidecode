/**
 * The check that holds the mock's events to the protocol: it takes what the
 * contract's fixtures show, and refuses what they say must be refused.
 */
import { describe, expect, it } from 'vitest';
import { fixturesAvailable, listFixtures, readFixture, readInvalidFixture } from './fixtures';
import { isEvent } from './protocolSchema';

describe.runIf(fixturesAvailable())('an event held to the schema', () => {
  it('is one that the fixtures show', () => {
    const shown = listFixtures('events');

    expect(shown.length).toBeGreaterThan(30);
    for (const { name } of shown) expect(isEvent(readFixture(name)), name).toBe(true);
  });

  it.each([
    'approval_option_style',
    'approval_reason_too_long',
    'approval_without_danger',
    'bad_kind',
    'delta_on_done',
    'missing_block_id',
    'queue_attachments_zero',
    'seq_negative',
    'seq_wrong_type',
  ])('is refused as %s', (name) => {
    expect(isEvent(readInvalidFixture(`events__${name}.json`))).toBe(false);
  });
});
