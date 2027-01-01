/**
 * What a refused send hands back to its session's draft. The first message of a
 * new session leaves from a page of its own, so the refusal can only be told
 * where the session is opened next, with the words it is about.
 */
import { describe, expect, it } from 'vitest';
import { MAX_CARRIED, type AttachmentDraft } from '../src/features/chat/attachments';
import { saysNoConnection, saysOffline } from '../src/lib/errors';
import { draftOf, EMPTY_DRAFT, useDrafts } from '../src/stores/drafts';
import { draftBack, stepTo } from '../src/stores/inputHistory';
import { strings, stringTables } from '../src/strings';

const KEY = 'dev-1/ses-1';

const file = (name: string): AttachmentDraft => ({
  name,
  mime: 'text/plain',
  size: 1,
  data_base64: 'eA==',
});

const drafts = () => useDrafts.getState();
const draft = () => draftOf(KEY)(drafts());

const refuse = (text: string, attachments: AttachmentDraft[] = []): void =>
  drafts().refuse(KEY, { text, attachments, reason: 'The device is offline.' });

describe('a refused send', () => {
  it('hands back the words and the files, and keeps the reason with them', () => {
    refuse('fix the flaky test', [file('trace.log')]);

    expect(draft()).toEqual({
      text: 'fix the flaky test',
      attachments: [file('trace.log')],
      returned: 'fix the flaky test',
      returnedCommand: null,
      returnedFiles: [file('trace.log')],
      editing: null,
      walk: null,
      filesBehind: [],
      refused: ['The device is offline.'],
    });
  });

  it('writes over nothing that is newer, but goes in front of it, and says why', () => {
    drafts().setText(KEY, 'newer words');
    drafts().addAttachments(KEY, [file('newer.log')]);

    refuse('fix the flaky test', [file('trace.log')]);

    expect(draft().text).toBe('fix the flaky test\n\nnewer words');
    expect(draft().attachments).toEqual([file('trace.log'), file('newer.log')]);
    expect(draft().refused).toEqual(['The device is offline.']);
  });

  it('leaves the words alone when it brings back files alone', () => {
    drafts().setText(KEY, 'newer words');

    refuse('', [file('trace.log')]);

    expect(draft().text).toBe('newer words');
    expect(draft().attachments).toEqual([file('trace.log')]);
  });

  it('gives the words to the draft set aside while a queued message is edited', () => {
    drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });

    refuse('fix the flaky test', [file('trace.log')]);
    expect(draft().text).toBe('a queued message');
    expect(draft().refused).toEqual(['The device is offline.']);

    drafts().endEdit(KEY);
    expect(draft().text).toBe('fix the flaky test');
    expect(draft().attachments).toEqual([file('trace.log')]);
  });
});

/** What was sent from the conversation itself, whose page may be open, left, or open again by then. */
describe('a send taken back', () => {
  const REASON = 'The device is offline.';
  const OTHER = 'The agent is not signed in.';
  /** What is left for the page to say, which is nothing where the reason waits with the words. */
  const takeBack = (
    text: string,
    attachments: AttachmentDraft[] = [],
    reason: string | null = REASON,
  ): readonly string[] | undefined => {
    let left: readonly string[] | undefined;
    drafts().takeBack(KEY, { text, attachments, reason }, (reasons) => (left = reasons));
    return left;
  };

  it('has its reason with it, over newer files as well', () => {
    drafts().addAttachments(KEY, [file('newer.log')]);

    expect(takeBack('fix the flaky test', [file('trace.log')])).toEqual([]);
    expect(draft()).toEqual({
      text: 'fix the flaky test',
      attachments: [file('trace.log'), file('newer.log')],
      returned: 'fix the flaky test',
      returnedCommand: null,
      returnedFiles: [file('trace.log')],
      editing: null,
      walk: null,
      filesBehind: [],
      refused: [REASON],
    });
  });

  it.each<[string, string, () => unknown, string]>([
    ['newer words', 'fix the flaky test', () => drafts().setText(KEY, 'newer words'), 'fix the flaky test\n\nnewer words'],
    ['newer words, and it had none', '', () => drafts().setText(KEY, 'newer words'), 'newer words'],
    ['newer files alone, and it had no words', '', () => drafts().addAttachments(KEY, [file('newer.log')]), ''],
  ])('has its reason with it where the field holds %s', (_, text, write, words) => {
    write();

    expect(takeBack(text, [file('trace.log')])).toEqual([]);
    expect(draft()).toMatchObject({ text: words, refused: [REASON] });
    expect(draft().attachments[0]).toEqual(file('trace.log'));
  });

  it('leaves its reason to the page where the field holds a queued message', () => {
    drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });

    expect(takeBack('fix the flaky test', [file('trace.log')])).toEqual([REASON]);
    expect(draft()).toMatchObject({ text: 'a queued message', refused: [] });
  });

  // An answer picked on its card brings nothing back, so over newer words its reason would be read as theirs.
  it('leaves its reason to the page over newer words if it had neither words nor files', () => {
    drafts().setText(KEY, 'newer words');

    expect(takeBack('')).toEqual([REASON]);
    expect(draft()).toMatchObject({ text: 'newer words', refused: [] });
  });

  // An answer picked on its card, which leaves the file to the next message.
  it('has its reason with it though it had neither words nor files, beside a file that waits there', () => {
    drafts().addAttachments(KEY, [file('trace.log')]);

    expect(takeBack('')).toEqual([]);
    expect(draft()).toMatchObject({ text: '', attachments: [file('trace.log')], refused: [REASON] });
  });

  it('is only its words where there is nothing to say of it', () => {
    expect(takeBack('release/1.2', [], null)).toEqual([]);
    expect(draft()).toMatchObject({ text: 'release/1.2', refused: [] });
  });

  it('gives its words to the draft set aside while a queued message is edited', () => {
    drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });
    takeBack('fix the flaky test', [file('trace.log')]);

    drafts().endEdit(KEY);
    expect(draft()).toMatchObject({ text: 'fix the flaky test', attachments: [file('trace.log')] });
  });

  it('goes on behind the one before it, words after words and files after files', () => {
    takeBack('fix the flaky test', [file('trace.log')]);

    expect(takeBack('and the slow one', [file('slow.log')], OTHER)).toEqual([]);
    expect(draft()).toMatchObject({
      text: 'fix the flaky test\n\nand the slow one',
      attachments: [file('trace.log'), file('slow.log')],
      refused: [REASON, OTHER],
    });
  });

  it('says a reason once that it has in common with the one before it, and goes on for a third', () => {
    for (const text of ['one', 'two', 'three']) expect(takeBack(text)).toEqual([]);
    expect(draft()).toMatchObject({ text: 'one\n\ntwo\n\nthree', refused: [REASON] });
  });

  it('leaves no gap for one that had files alone', () => {
    takeBack('', [file('trace.log')]);
    takeBack('and the slow one', [file('slow.log')]);
    takeBack('', [file('last.log')]);
    expect(draft()).toMatchObject({
      text: 'and the slow one',
      attachments: ['slow.log', 'trace.log', 'last.log'].map(file),
    });
  });

  it('puts its files behind those that came back before, and in front of newer ones', () => {
    takeBack('fix the flaky test', [file('trace.log')]);
    drafts().addAttachments(KEY, [file('newer.log')]);
    takeBack('and the slow one', [file('slow.log')]);
    takeBack('and all the others', [file('last.log')]);
    expect(draft().attachments).toEqual(['trace.log', 'slow.log', 'last.log', 'newer.log'].map(file));
  });

  it('says so when there is no room for all of its files', () => {
    const five = (name: string) => Array.from({ length: 5 }, (_, i) => file(`${name}-${i}.log`));
    takeBack('fix the flaky test', five('first'));
    takeBack('and the slow one', five('second'));

    expect(draft().attachments).toEqual([...five('first'), ...five('second')].slice(0, MAX_CARRIED));
    expect(draft().refused).toEqual([REASON, strings.compose.attachTooMany(MAX_CARRIED)]);
  });

  // It is about the words, and they are as they came for all of these.
  it.each<[string, () => unknown]>([
    ['its reason was dismissed or is over', () => drafts().forgetRefusal(KEY)],
    ['a file was taken out', () => drafts().removeAttachment(KEY, 0)],
    [
      'they were written over and put back',
      () => ['newer words', 'fix the flaky test'].forEach((text) => drafts().setText(KEY, text)),
    ],
  ])('goes on behind the one before it though %s', (_, change) => {
    takeBack('fix the flaky test', [file('trace.log')]);
    change();

    expect(takeBack('and the slow one', [], OTHER)).toEqual([]);
    expect(draft().text).toBe('fix the flaky test\n\nand the slow one');
    expect(draft().refused).toContain(OTHER);
  });

  it('goes in front of what the person has made of the one before it', () => {
    takeBack('fix the flaky test');
    drafts().setText(KEY, 'fix the flaky test, please');

    expect(takeBack('and the slow one', [], OTHER)).toEqual([]);
    expect(draft().text).toBe('and the slow one\n\nfix the flaky test, please');
  });

  it('goes between the one before it and what was written behind that', () => {
    takeBack('fix the flaky test');
    drafts().setText(KEY, 'fix the flaky test\n\nnewer words');

    expect(takeBack('and the slow one', [], OTHER)).toEqual([]);
    expect(draft()).toMatchObject({
      text: 'fix the flaky test\n\nand the slow one\n\nnewer words',
      refused: [REASON, OTHER],
    });
  });

  it('has the field to itself once the one before it was sent again', () => {
    takeBack('fix the flaky test');
    drafts().clear(KEY);
    takeBack('and the slow one');
    expect(draft().text).toBe('and the slow one');
  });

  it('goes on behind the first message of a new session, which came back another way', () => {
    refuse('fix the flaky test');
    takeBack('and the slow one');
    refuse('and all the others');
    expect(draft().text).toBe('fix the flaky test\n\nand the slow one\n\nand all the others');
  });

  it.each([
    ['has set it aside', false],
    ['had it back before', true],
  ])('goes on behind the one before it where an edit %s', (_, before) => {
    const edit = () => drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });
    if (before) takeBack('fix the flaky test');
    edit();
    if (!before) takeBack('fix the flaky test');
    // The field holds the queued message, so the page is what says why.
    expect(takeBack('and the slow one')).toEqual([REASON]);
    expect(draft().text).toBe('a queued message');

    drafts().endEdit(KEY);
    expect(draft().text).toBe('fix the flaky test\n\nand the slow one');
    takeBack('and all the others');
    expect(draft().text).toBe('fix the flaky test\n\nand the slow one\n\nand all the others');
  });
});

describe('the reason a send came back', () => {
  const write = (text: string) => () => drafts().setText(KEY, text);
  const attach = (name: string) => () => void drafts().addAttachments(KEY, [file(name)]);
  const takeOut = (index: number) => () => drafts().removeAttachment(KEY, index);

  // Which changes to the words are none to what came back is in `fixtures/interface/composer.json`, `reason`.
  it.each<[string, (() => void)[]]>([
    ['writes on behind it', [write('fix the flaky test again'), write('fix the flaky test\n\nthen lint')]],
    ['adds a file and takes that out', [attach('newer.log'), takeOut(1)]],
  ])('stays while the person %s, and leaves with the next send', (_, steps) => {
    refuse('fix the flaky test', [file('trace.log')]);
    for (const step of steps) step();
    expect(draft().refused).toEqual(['The device is offline.']);

    // What a send does with the draft it takes.
    drafts().clear(KEY);
    expect(draft()).toBe(EMPTY_DRAFT);
  });

  it.each<[string, () => void]>([
    ['its words are others', write('fix all of them')],
    ['a file of it is taken out', takeOut(0)],
  ])('goes once %s', (_, change) => {
    refuse('fix the flaky test', [file('trace.log')]);
    change();
    expect(draft().refused).toEqual([]);
  });

  describe('of a command that went behind newer words', () => {
    const NEWER = 'what does CI say?';
    const back = (text: string) => drafts().refuse(KEY, { text, attachments: [], command: true, reason: 'It is busy.' });

    it('stays while those are changed, and goes with the command', () => {
      write(NEWER)();
      back('/compact');
      write('/compact')();
      write(`${NEWER} Now?\n\n/compact`)();
      expect(draft().refused).toEqual(['It is busy.']);
      write(`${NEWER} Now?`)();
      expect(draft().refused).toEqual([]);
    });

    it('goes with either of two', () => {
      for (const change of ['/compac\n\n/review', '/compact']) {
        drafts().reset();
        write(NEWER)();
        back('/compact');
        back('/review');
        expect(draft().returnedCommand).toBe('/compact\n\n/review');
        write(`${NEWER}\n\n${change}`)();
        expect(draft().refused).toEqual([]);
      }
    });

    it('goes with the first of two that came back before the second had newer words in front', () => {
      write(NEWER)();
      back('/compact');
      write('/compact')();
      back('/review');
      expect(draft()).toMatchObject({ text: '/compact\n\n/review', refused: ['It is busy.'] });
      write('/compac\n\n/review')();
      expect(draft().refused).toEqual([]);
    });

    it('is about the last of two where the person wrote on behind the first', () => {
      write(NEWER)();
      back('/compact');
      write(`${NEWER}\n\n/compact\n\nthen lint`)();
      back('/review');
      expect(draft().returnedCommand).toBe('/review');
      expect(draft().refused).toEqual(['It is busy.']);
    });

    it('is still about it once a queued message has been edited', () => {
      write(NEWER)();
      back('/compact');
      drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });
      write('another queued message')();
      drafts().endEdit(KEY);
      expect(draft().refused).toEqual(['It is busy.']);
      write(NEWER)();
      expect(draft().refused).toEqual([]);
    });
  });

  it('stays where nothing came back with it that could be changed', () => {
    refuse('');
    write('newer words')();
    write('other words')();
    expect(draft().refused).toEqual(['The device is offline.']);
  });

  it('takes no line with it that is about something later', () => {
    refuse('fix the flaky test');
    write('fix all of them')();
    refuse('');
    write('fix all of them, please')();
    expect(draft().refused).toEqual(['The device is offline.']);
  });

  it('is there with nothing else to show, until it is forgotten', () => {
    refuse('');
    expect(draft().refused).toEqual(['The device is offline.']);

    drafts().forgetRefusal(KEY);
    expect(drafts().drafts).toEqual({});
  });

  it('can be forgotten without touching the words', () => {
    refuse('fix the flaky test', [file('trace.log')]);
    drafts().forgetRefusal(KEY);

    expect(draft()).toEqual({
      text: 'fix the flaky test',
      attachments: [file('trace.log')],
      returned: 'fix the flaky test',
      returnedCommand: null,
      returnedFiles: [file('trace.log')],
      editing: null,
      walk: null,
      filesBehind: [],
      refused: [],
    });
  });

  // Said in the language of that moment, and the language can have changed since.
  it.each(Object.entries(stringTables))(
    'is forgotten once it is over, said in %s, and no other is',
    (_, { errors }) => {
      const other = 'dev-1/ses-2';
      drafts().refuse(KEY, { text: 'fix the flaky test', attachments: [], reason: errors.disconnected });
      drafts().refuse(other, { text: 'and the slow one', attachments: [], reason: errors.deviceOffline });

      drafts().forgetRefusals(saysNoConnection);
      expect(draft()).toMatchObject({ text: 'fix the flaky test', refused: [] });
      expect(draftOf(other)(drafts()).refused).toEqual([errors.deviceOffline]);

      drafts().forgetRefusals((reason, key) => saysOffline(reason) && key === KEY);
      expect(draftOf(other)(drafts()).refused).toEqual([errors.deviceOffline]);
      drafts().forgetRefusals((reason, key) => saysOffline(reason) && key === other);
      expect(draftOf(other)(drafts())).toMatchObject({ text: 'and the slow one', refused: [] });
    },
  );

  it('leaves the reason of another one that came back with it', () => {
    const { deviceOffline, timeout } = strings.errors;
    for (const reason of [deviceOffline, timeout]) {
      drafts().refuse(KEY, { text: 'fix the flaky test', attachments: [], reason });
    }
    drafts().forgetRefusals(saysOffline);
    expect(draft().refused).toEqual([timeout]);
  });

  it('belongs to one session, and to one account', () => {
    refuse('fix the flaky test');
    expect(draftOf('dev-1/ses-2')(drafts()).refused).toEqual([]);

    drafts().reset();
    expect(draft().refused).toEqual([]);
  });
});

describe('what else failed in a conversation', () => {
  const ELSEWHERE = 'dev-2/ses-2';
  const NOT_SIGNED_IN = { reason: 'The agent is not signed in.' };

  it('is no reason of its draft, and stays when a message leaves the field', () => {
    drafts().setText(KEY, 'fix the flaky test');
    drafts().setFailure(KEY, NOT_SIGNED_IN);
    expect(draft().refused).toEqual([]);

    drafts().clear(KEY);
    expect(drafts().failures).toEqual({ [KEY]: NOT_SIGNED_IN });
  });

  it('belongs to one conversation, and to one account', () => {
    drafts().setFailure(KEY, NOT_SIGNED_IN);
    drafts().setFailure(ELSEWHERE, NOT_SIGNED_IN);
    drafts().setFailure(KEY, null);
    expect(drafts().failures).toEqual({ [ELSEWHERE]: NOT_SIGNED_IN });

    drafts().reset();
    expect(drafts().failures).toEqual({});
  });

  it('is over together with what came back for the same reason', () => {
    drafts().setFailure(KEY, { reason: strings.errors.deviceOffline });
    drafts().setFailure(ELSEWHERE, { reason: strings.errors.deviceOffline });
    drafts().forgetRefusals((reason, key) => saysOffline(reason) && key === KEY);
    expect(drafts().failures).toEqual({ [ELSEWHERE]: { reason: strings.errors.deviceOffline } });
  });
});

// Which words the walk shows is in `fixtures/interface/input-history.json`; this is what becomes of it
// once something other than the walk takes the field.
describe('a walk through what was sent', () => {
  const PAST = { id: 'm1', text: 'run the tests' };
  const walkFrom = (words: string): void => {
    drafts().setText(KEY, words);
    drafts().setWalked(KEY, stepTo(draft(), PAST));
  };

  it('is a part of its draft, which is there also when nothing was being written', () => {
    walkFrom('');
    expect(draft()).toMatchObject({ text: PAST.text, walk: { at: 'm1', shown: PAST.text, draft: '' } });

    drafts().setText(KEY, '');
    expect(draft().walk).not.toBeNull();
    expect(draftOf('dev-1/ses-2')(drafts()).walk).toBeNull();
  });

  it('is over once the conversation is left, and the draft is what it is without one', () => {
    walkFrom('half a thought');
    drafts().endWalk(KEY);
    expect(draft()).toEqual({ ...EMPTY_DRAFT, text: 'half a thought' });

    const { drafts: before } = drafts();
    drafts().endWalk(KEY);
    expect(drafts().drafts).toBe(before);

    walkFrom('');
    drafts().endWalk(KEY);
    expect(drafts().drafts).toEqual({});
  });

  it('is gone when the account signs out', () => {
    walkFrom('half a thought');
    drafts().reset();
    expect(draft()).toEqual(EMPTY_DRAFT);
  });

  it('leaves what was being written in the field once a message has left, without its files', () => {
    walkFrom('half a thought');
    drafts().addAttachments(KEY, [file('trace.log')]);
    drafts().clear(KEY);
    expect(draft()).toEqual({ ...EMPTY_DRAFT, text: 'half a thought' });
  });

  it('leaves the files as well where an answer or a command has left', () => {
    walkFrom('half a thought');
    drafts().addAttachments(KEY, [file('trace.log')]);
    drafts().clearText(KEY);
    expect(draft()).toMatchObject({ text: 'half a thought', walk: null, attachments: [file('trace.log')] });
  });

  it('leaves nothing behind where nothing was being written', () => {
    walkFrom('');
    drafts().clear(KEY);
    expect(drafts().drafts).toEqual({});
  });

  it.each<[string, () => void]>([
    ['a message', () => drafts().clear(KEY)],
    ['a command', () => drafts().clearText(KEY)],
  ])('keeps why the draft came back until its words are changed, also once %s has left', (_, leaves) => {
    refuse('fix the flaky test');
    drafts().setWalked(KEY, stepTo(draft(), PAST));
    drafts().setText(KEY, 'run the slow tests');
    expect(draft().refused).toEqual(['The device is offline.']);

    leaves();
    expect(draft()).toMatchObject({ text: 'fix the flaky test', refused: ['The device is offline.'] });
    drafts().setText(KEY, 'fix the test');
    expect(draft().refused).toEqual([]);
  });

  it.each<[string, () => void]>([
    ['a message', () => drafts().clear(KEY)],
    ['a command', () => drafts().clearText(KEY)],
  ])('keeps why a file of the draft came back until that is taken out, also once %s has left', (_, leaves) => {
    refuse('', [file('trace.log')]);
    walkFrom('half a thought');
    leaves();
    expect(draft()).toMatchObject({
      text: 'half a thought',
      attachments: [file('trace.log')],
      refused: ['The device is offline.'],
    });
    drafts().removeAttachment(KEY, 0);
    expect(draft().refused).toEqual([]);
  });

  it.each<[string, () => void]>([
    ['the draft is back in the field', () => drafts().setWalked(KEY, draftBack(draft()))],
    ['the conversation is left', () => drafts().endWalk(KEY)],
    ['a message has left', () => drafts().clear(KEY)],
    ['a command has left', () => drafts().clearText(KEY)],
    ['a queued message is edited', () => drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' })],
    ['words come back', () => refuse('fix the flaky test')],
  ])('keeps no files behind it once %s', (_, end) => {
    drafts().addAttachments(KEY, [file('trace.log')]);
    walkFrom('half a thought');
    expect(draft().filesBehind).toEqual([file('trace.log')]);
    end();
    expect(draft().walk).toBeNull();
    expect(draft().filesBehind).toEqual([]);
  });

  it('is left with what there was to say of anything else', () => {
    refuse('');
    drafts().setWalked(KEY, stepTo(draft(), PAST));
    drafts().clear(KEY);
    expect(drafts().drafts).toEqual({});
  });

  it('is over before a queued message is edited, which sets the draft itself aside', () => {
    walkFrom('half a thought');
    drafts().beginEdit(KEY, { ts: 7, text: 'a queued message' });
    expect(draft()).toMatchObject({
      text: 'a queued message',
      walk: null,
      editing: { aside: { text: 'half a thought' } },
    });

    drafts().endEdit(KEY);
    expect(draft()).toMatchObject({ text: 'half a thought', walk: null });
  });

  it('is over before words come back, which go in front of the draft', () => {
    walkFrom('half a thought');
    refuse('fix the flaky test');
    expect(draft()).toMatchObject({ text: 'fix the flaky test\n\nhalf a thought', walk: null });
  });

  it('goes on when a refused send has nothing to give back', () => {
    walkFrom('half a thought');
    refuse('');
    expect(draft()).toMatchObject({ text: PAST.text, walk: { draft: 'half a thought' } });
  });

  it('keeps a changed input behind the draft when something ends it', () => {
    walkFrom('half a thought');
    drafts().setText(KEY, 'run the slow tests');
    refuse('fix the flaky test');
    expect(draft().text).toBe('fix the flaky test\n\nhalf a thought\n\nrun the slow tests');
  });
});
