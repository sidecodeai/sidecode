/**
 * What waits to go back into a draft while its field is being written in, and what ends the wait. How a
 * field knows that it is written in, and where the caret is afterwards, is in `composer-returns.test.tsx`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { saysOffline } from '../src/lib/errors';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { letIn, openField, type OpenField } from '../src/stores/returning';
import { strings } from '../src/strings';

const KEY = 'dev-1/ses-1';
const REASON = 'The agent is not signed in.';

const drafts = () => useDrafts.getState();
const draft = () => draftOf(KEY)(drafts());
const refuse = (text: string, reason = REASON): void => drafts().refuse(KEY, { text, attachments: [], reason });

let free: boolean;
let onReturn: ReturnType<typeof vi.fn<OpenField['onReturn']>>;
let leave: () => void;

beforeEach(() => {
  free = false;
  onReturn = vi.fn<OpenField['onReturn']>();
  leave = openField(KEY, { isFree: () => free, onReturn });
  drafts().setText(KEY, 'newer words');
});

afterEach(() => leave());

describe('what comes back to a field that is being written in', () => {
  it('waits, and goes in once the field is free, in the order it came', () => {
    refuse('fix the flaky test');
    letIn(KEY);
    free = true;
    // Not past the one that is still waiting.
    refuse('and the slow one');
    expect(draft()).toMatchObject({ text: 'newer words', refused: [] });

    letIn(KEY);
    expect(draft()).toMatchObject({
      text: 'fix the flaky test\n\nand the slow one\n\nnewer words',
      refused: [REASON],
    });
    expect(onReturn).toHaveBeenCalledTimes(2);
  });

  it('is there at once where another conversation is on screen', () => {
    drafts().refuse('dev-1/ses-2', { text: 'fix the flaky test', attachments: [], reason: REASON });
    expect(draftOf('dev-1/ses-2')(drafts()).text).toBe('fix the flaky test');
  });

  it('has nothing to wait for if it brings nothing but its reason', () => {
    refuse('');
    expect(draft()).toMatchObject({ text: 'newer words', refused: [REASON] });
    expect(onReturn).not.toHaveBeenCalled();
  });

  it.each<[string, () => void, string]>([
    ['the draft was sent', () => drafts().clear(KEY), 'fix the flaky test'],
    ['its words were sent as an answer', () => drafts().clearText(KEY), 'fix the flaky test'],
  ])('goes in behind it once %s', (_, end, words) => {
    refuse('fix the flaky test');
    end();
    expect(draft()).toMatchObject({ text: words, refused: [REASON] });
  });

  it('goes into the draft that is set aside for a queued message', () => {
    refuse('fix the flaky test');
    drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });
    expect(draft()).toMatchObject({
      text: 'a queued message',
      editing: { aside: { text: 'fix the flaky test\n\nnewer words' } },
    });
  });

  it('goes in once the person has left the page', async () => {
    refuse('fix the flaky test');
    leave();
    await Promise.resolve();
    expect(draft().text).toBe('fix the flaky test\n\nnewer words');
    // Nobody's caret is in it any more.
    expect(onReturn).not.toHaveBeenCalled();
  });

  it('says nothing of a reason that is over by then', () => {
    refuse('fix the flaky test', strings.errors.deviceOffline);
    refuse('and the slow one');
    drafts().forgetRefusals(saysOffline);
    drafts().clear(KEY);
    expect(draft()).toMatchObject({ text: 'fix the flaky test\n\nand the slow one', refused: [REASON] });
  });

  it('is nobody’s once the account has signed out', () => {
    refuse('fix the flaky test');
    drafts().reset();
    free = true;
    letIn(KEY);
    expect(drafts().drafts).toEqual({});
  });
});
