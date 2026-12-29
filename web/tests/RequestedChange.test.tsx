/** A person allows a change by what its card shows: where every file of it is, how much it is, and nothing hidden. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { ApprovalCard } from '../src/features/chat/blocks/ApprovalCard';
import { DiffView } from '../src/features/chat/blocks/DiffView';
import type { ApprovalEvent, DiffInfo } from '../src/protocol/types';
import { useSettings } from '../src/stores/settings';

const A_LINE = '@@ -0,0 +1 @@\n+x\n';
const WHOLE = '/Users/me/dev/orbit/server/clock.py';
const BINARY = 'Binary files a/web/logo.png and b/web/logo.png differ\n';

const change = (path: string, patch: string | undefined = A_LINE): DiffInfo => ({ path, additions: 1, deletions: 0, patch });
const patchOf = (paths: string[]): string => paths.map((path) => `--- a/${path}\n+++ b/${path}\n${A_LINE}`).join('');

const element = (request: Partial<ApprovalEvent>) => {
  const event: ApprovalEvent = {
    seq: 1,
    ts: 1,
    kind: 'approval',
    block_id: 'ap-1',
    request_id: 'req-1',
    tool: 'write_to_file',
    tool_kind: 'edit',
    title: 'Edit clock.py',
    input: {},
    status: 'pending',
    options: [{ id: 'allow', label: 'Allow once', style: 'primary' }],
    ...request,
  };
  return <ApprovalCard event={event} sessionKey="dev-1/ses-1" onDecide={vi.fn()} />;
};
const draw = (request: Partial<ApprovalEvent>) => render(element(request));

const all = (selector: string) => [...document.querySelectorAll(selector)];
const texts = (selector: string) => all(selector).map((part) => part.textContent);
/** What stands under the title, line by line: paths and counts. */
const said = () => texts('.ask-object');
/** The heading of every card: the file, its folder among several, how much of it changes. */
const heads = () =>
  all('.code-card-head').map((head) =>
    ['.file-name', '.code-card-folder', '.code-card-aside'].flatMap((part) => head.querySelector(part)?.textContent ?? []).join(' '),
  );
const lines = () => texts('.diff-line').map((line) => line?.replace(/\n$/, ''));
/** The patch as it came, where no file could be read out of it. */
const unread = () => texts('.ask-patch .ask-text');

afterEach(() => {
  useSettings.setState({ language: 'en' });
});

describe('where the file of a change is', () => {
  it('is said whole where only the change has it, its names in one piece each', () => {
    draw({ diff: change(WHOLE) });
    expect(said()).toEqual(['~/dev/orbit/server/clock.py']);
    expect(texts('.ask-object > .path-part')).toEqual(['~/', 'dev/', 'orbit/', 'server/', 'clock.py']);
    expect(heads()).toEqual(['clock.py +1 −0']);
  });

  it('is said under a reason as well, which names no more than the file', () => {
    draw({ title: 'clock.py', reason: 'Freeze the clock', diff: change(WHOLE) });
    expect(said()).toEqual(['clock.py', '~/dev/orbit/server/clock.py']);
  });

  it.each([
    ['the title has it', { title: WHOLE, diff: change(WHOLE) }, ['~/dev/orbit/server/clock.py']],
    [
      'the input has it, and the change the end of it',
      { title: 'clock.py', input: { file_path: WHOLE }, diff: change('server/clock.py') },
      ['~/dev/orbit/server/clock.py'],
    ],
    ['the file is in no folder', { title: 'clock.py', diff: change('clock.py') }, []],
  ])('is not said twice: %s', (_, request, once) => {
    draw(request);
    expect(said()).toEqual(once);
  });

  it('is said where the path in the title only ends like it', () => {
    draw({ title: WHOLE, diff: change('er/clock.py') });
    expect(said()).toEqual(['~/dev/orbit/server/clock.py', 'er/clock.py']);
  });

  it('is said of the only file of several that arrived, which has no folder on its card', () => {
    const diff = change('/Users/me/dev/orbit/setup.py', patchOf(['setup.py']));
    draw({ title: 'setup.py +2 more', diff });
    expect(said()).toEqual(['3 files · +1 −0', '~/dev/orbit/setup.py']);
  });

  it('is left to the cards of several files, each of which has its folder', () => {
    draw({ title: 'server/a.py +1 more', diff: change('server/a.py', patchOf(['server/a.py', 'web/b.py'])) });
    expect(said()).toEqual(['2 files · +1 −0']);
    expect(heads()).toEqual(['a.py server +1 −0', 'b.py web +1 −0']);
  });

  it('is said of a file with nothing in it, the patch of which is empty', () => {
    draw({ title: 'Edit __init__.py', diff: { path: '/Users/me/dev/orbit/server/__init__.py', additions: 0, deletions: 0, patch: '' } });
    expect(said()).toEqual(['~/dev/orbit/server/__init__.py', '+0 −0']);
    expect(all('.ask-change, .ask-patch')).toEqual([]);
  });
});

describe('a patch no file can be found in', () => {
  it('is shown as it came, under the path and the count', () => {
    draw({ title: 'Edit logo.png', diff: change('/Users/me/dev/orbit/web/logo.png', BINARY) });
    expect(said()).toEqual(['~/dev/orbit/web/logo.png', '+1 −0']);
    expect(unread()).toEqual([BINARY]);
    expect(heads()).toEqual([]);
  });

  it('is shown under the number of files as well', () => {
    draw({ title: 'logo.png +1 more', diff: change('/Users/me/dev/orbit/web/logo.png', BINARY) });
    expect(said()).toEqual(['2 files · +1 −0', '~/dev/orbit/web/logo.png']);
    expect(unread()).toEqual([BINARY]);
  });

  it('hides nothing, and folds like a command', () => {
    const patch = Array.from({ length: 12 }, (_, i) => `Binary files a/${i}\u202e.png and b/${i}.png differ\n`).join('');
    draw({ title: 'logo.png', diff: change('logo.png', patch) });
    expect(unread()).toEqual([patch.replaceAll('\u202e', 'U+202E')]);
    expect(all('.ask-patch .ask-unseen')).toHaveLength(12);
  });
});

describe('a file among others that has no lines to draw', () => {
  const PICTURES = 'Binary files a/web/logo.png and b/web/logo.png differ\nBinary files /dev/null and b/web/icon\u202e.png differ\n';
  const mixed = change('server/a.py', patchOf(['server/a.py']) + PICTURES + patchOf(['web/b.py']));

  it('is listed under the cards of the others, and nothing counts it', () => {
    draw({ title: 'server/a.py +3 more', diff: { ...mixed, additions: 2 } });
    expect(said()).toEqual(['4 files · +2 −0']);
    expect(heads()).toEqual(['a.py server +1 −0', 'b.py web +1 −0']);
    expect(unread()).toEqual([PICTURES.replace('\u202e', 'U+202E')]);
    expect(texts('.ask-patch .ask-unseen')).toEqual(['U+202E']);
    expect(all('.ask-change, .ask-patch').map((part) => part.classList[0])).toEqual(['ask-change', 'ask-patch']);
  });

  it('is listed where the title does not count it either', () => {
    draw({ title: 'server/a.py', diff: change('server/a.py', patchOf(['server/a.py']) + BINARY) });
    expect(heads()).toEqual(['a.py +1 −0']);
    expect(unread()).toEqual([BINARY]);
  });

  it.each([
    ['one that runs', 'diff --git a/run.sh b/run.sh\nold mode 100644\nnew mode 100755\n'],
    ['one that is moved', 'diff --git a/old.md b/new.md\nsimilarity index 100%\nrename from old.md\nrename to new.md\n'],
  ])('is listed with all git says of it: %s', (_, heading) => {
    draw({ title: 'server/a.py +1 more', diff: change('server/a.py', patchOf(['server/a.py']) + heading) });
    expect(said()).toEqual(['2 files · +1 −0']);
    expect(heads()).toEqual(['a.py server +1 −0']);
    expect(unread()).toEqual([heading]);
  });

  it('has what its card leaves out listed, where it has lines as well', () => {
    const heading = 'diff --git a/run.sh b/run.sh\nold mode 100644\nnew mode 100755\n';
    draw({ title: 'run.sh', diff: change('run.sh', `${heading}index 1..2\n${patchOf(['run.sh'])}`) });
    expect(heads()).toEqual(['run.sh +1 −0']);
    expect(unread()).toEqual([heading]);
  });

  it('is nothing in a step of the conversation', () => {
    render(<DiffView diff={mixed} others={3} />);
    expect(heads()).toEqual(['a.py server +1 −0', 'b.py web +1 −0']);
    expect(document.body).not.toHaveTextContent('Binary files');
  });
});

describe('how much a change is', () => {
  it('is said in all where the title does not count its files', () => {
    draw({ title: 'server/a.py', diff: { ...change('server/a.py', patchOf(['server/a.py', 'web/b.py'])), additions: 2 } });
    expect(said()).toEqual(['server/a.py', '+2 −0']);
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    expect(said()).toEqual(['server/a.py', '+2 −0']);
  });

  it('is said of a patch the device left out altogether', () => {
    draw({ title: 'clock.py', input: { file_path: WHOLE }, diff: { path: 'server/clock.py', additions: 4, deletions: 2, patch_truncated: true } });
    expect(said()).toEqual(['~/dev/orbit/server/clock.py', '+4 −2']);
    expect(screen.getByText('Cut short, so not all of it is shown')).toBeInTheDocument();
  });
});

describe('what the lines of a change hide', () => {
  it('is drawn as its code point, as in a command', () => {
    draw({ title: 'a.py', diff: change('a.py', '@@ -1,3 +1,3 @@ def \u2066go\n-rm \u202egpj.a\n+\u200brm a\n \tb') });
    expect(lines()).toEqual(['⋯ def U+2066go', '-rm U+202Egpj.a', '+U+200Brm a', ' \tb']);
    expect(texts('.diff-line > .ask-unseen')).toEqual(['U+2066', 'U+202E', 'U+200B']);
  });

  it('is drawn in what the input of an agent would change as well', () => {
    draw({ title: 'a.py', input: { file_path: '/w/a.py', old_string: 'pay\u200dment', new_string: 'payment' } });
    expect(lines()).toEqual(['-payU+200Dment', '+payment']);
  });

  it('is not the break of a line, whichever a file has', () => {
    draw({ title: 'a.py', diff: change('a.py', '@@ -1 +1 @@\n-a\r\n+b\rc\r\n') });
    expect(texts('.diff-line')).toEqual(['-a\r\n', '+bU+000Dc\r\n']);
  });
});
