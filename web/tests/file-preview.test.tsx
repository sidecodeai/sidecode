/**
 * A file an agent names, shown on a press (A77, `protocol/PROTOCOL.md` § 8, rule 28): what is asked
 * for and when, what each kind of file looks like, and what is said when there is nothing to show.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Markdown from '../src/features/chat/Markdown';
import { ShowsFiles } from '../src/features/chat/files/ShowsFiles';
import { STRETCH } from '../src/features/chat/files/readFile';
import { lineOf, piecesOf, readsAsMarkdown, textIn } from '../src/features/chat/files/shownText';
import { bytesToBase64, textToBase64 } from '../src/lib/base64';
import { copyText } from '../src/lib/clipboard';
import { rpc } from '../src/lib/gateway';
import { RequestError } from '../src/lib/ws';
import type { FilePiece } from '../src/protocol/frames';
import { strings } from '../src/strings';

vi.mock('../src/lib/clipboard', () => ({ copyText: vi.fn(() => Promise.resolve()) }));
vi.mock('../src/lib/gateway', () => ({ rpc: vi.fn() }));

const asked = vi.mocked(rpc);
const answers = (...pieces: (FilePiece | RequestError)[]): void => {
  for (const piece of pieces) {
    if (piece instanceof RequestError) asked.mockRejectedValueOnce(piece);
    else asked.mockResolvedValueOnce(piece as never);
  }
};
const text = (words: string, more: Partial<FilePiece> = {}): FilePiece => ({
  path: '/work/notes.txt',
  size: words.length,
  modified: 7,
  kind: 'text',
  data: textToBase64(words),
  next: null,
  ...more,
});
const image = (more: Partial<FilePiece> = {}): FilePiece => ({
  path: '/work/a.png',
  size: 6,
  modified: 7,
  kind: 'image',
  mime: 'image/png',
  data: 'AAAA',
  next: null,
  ...more,
});
const refusal = (code: string): RequestError => new RequestError({ code, message: 'in English' });

/** An IntersectionObserver the test drives. */
class Sight {
  static ends: Sight[] = [];
  constructor(readonly callback: IntersectionObserverCallback) {}
  observe() {
    Sight.ends.push(this);
  }
  disconnect() {
    Sight.ends = Sight.ends.filter((end) => end !== this);
  }
  /** The person comes to where the text goes on. */
  static async comes() {
    await waitFor(() => expect(Sight.ends).toHaveLength(1));
    const [end] = Sight.ends as [Sight];
    const sighting = { isIntersecting: true } as IntersectionObserverEntry;
    act(() => end.callback([sighting], end as unknown as IntersectionObserver));
  }
}

beforeEach(() => {
  asked.mockReset();
  Sight.ends = [];
  vi.stubGlobal('IntersectionObserver', Sight);
  vi.mocked(copyText).mockClear();
  URL.createObjectURL = vi.fn(() => 'blob:picture');
  URL.revokeObjectURL = vi.fn();
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function press(path: string, offered = true, said = `See \`${path}\`.`): Promise<HTMLElement> {
  render(
    <ShowsFiles sessionId="s1" offered={offered}>
      <Markdown text={said} />
    </ShowsFiles>,
  );
  await userEvent.click(screen.getByRole('button', { name: `${strings.files.show} ${path}` }));
  return screen.getByRole('dialog');
}

describe('what is asked for', () => {
  it('is nothing before the press, and then the path without its line', async () => {
    answers(text('one\ntwo\nthree'));
    render(
      <ShowsFiles sessionId="s1" offered>
        <Markdown text="See `docs/notes.txt:2`." />
      </ShowsFiles>,
    );
    expect(asked).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: `${strings.files.show} docs/notes.txt:2` }));

    expect(asked).toHaveBeenCalledExactlyOnceWith('session.file', { session_id: 's1', path: 'docs/notes.txt' });
    expect((await screen.findByText('two')).tagName).toBe('MARK');
  });

  it('is one piece after another, joined before they are read', async () => {
    const whole = new TextEncoder().encode('标题');
    answers(
      text('', { data: bytesToBase64(whole.subarray(0, 4)), next: 4 }),
      text('', { data: bytesToBase64(whole.subarray(4)), next: null }),
    );
    await press('notes.txt');

    expect(await screen.findByText('标题')).toBeInTheDocument();
    expect(asked).toHaveBeenLastCalledWith('session.file', {
      session_id: 's1',
      path: '/work/notes.txt',
      offset: 4,
    });
  });

  it('is all of an image, which begins again once where it was written meanwhile', async () => {
    answers(image({ next: 3 }), refusal('conflict'), image({ next: 3 }), image());
    await press('a.png');
    expect(await screen.findByRole('img')).toBeInTheDocument();
    expect(asked).toHaveBeenCalledTimes(4);
    expect(asked).toHaveBeenLastCalledWith('session.file', {
      session_id: 's1',
      path: '/work/a.png',
      offset: 3,
      modified: 7,
    });
  });

  it('says how much of a large image is here', async () => {
    let answer: (piece: FilePiece) => void = () => undefined;
    asked.mockResolvedValueOnce(image({ size: 9, next: 3 }) as never);
    asked.mockReturnValueOnce(new Promise((resolve) => (answer = resolve as never)));
    const dialog = await press('a.png');
    await waitFor(() => expect(dialog).toHaveTextContent('33%'));
    answer(image());
    expect(await screen.findByRole('img')).toBeInTheDocument();
    expect(dialog).not.toHaveTextContent('%');
  });

  it('is the next stretch of a long text each time its end comes in sight', async () => {
    const stretch = `${'a'.repeat(STRETCH - 1)}\n`;
    answers(text(stretch, { next: STRETCH }), text('then\n', { next: STRETCH + 5 }), text('last\n'));
    const dialog = await press('logs/run.log');
    await waitFor(() => expect(Sight.ends).toHaveLength(1));
    expect(asked).toHaveBeenCalledTimes(1);

    await Sight.comes();
    await waitFor(() => expect(dialog.querySelector('.file-text')).toHaveTextContent(/then last$/));
    expect(asked).toHaveBeenLastCalledWith('session.file', {
      session_id: 's1',
      path: '/work/notes.txt',
      offset: STRETCH + 5,
    });
    expect(Sight.ends).toHaveLength(0);
    expect(within(dialog).queryByText(strings.common.loading)).toBeNull();
  });

  it('is as much of a text as it takes to come to the line that was named', async () => {
    answers(text('a'.repeat(STRETCH), { next: STRETCH }), text('\n'.repeat(STRETCH), { next: 2 * STRETCH }));
    await press('logs/run.log:3');
    await waitFor(() => expect(document.querySelector('mark')).not.toBeNull());
    expect(asked).toHaveBeenCalledTimes(2);
  });

  it('keeps what it has where a text cannot be read on, and asks again on Try again', async () => {
    answers(text('a'.repeat(STRETCH), { next: STRETCH }), refusal('device_offline'), text('\nlast'));
    const dialog = await press('logs/run.log');
    await Sight.comes();
    expect(await screen.findByText(strings.files.offline)).toBeInTheDocument();
    expect(dialog.querySelector('.file-text')).not.toBeNull();

    await userEvent.click(within(dialog).getByRole('button', { name: strings.files.again }));
    await Sight.comes();
    await waitFor(() => expect(dialog.querySelector('.file-text')).toHaveTextContent(/last$/));
    expect(screen.queryByText(strings.files.offline)).toBeNull();
  });

  it('is no more of it once the dialog is closed', async () => {
    let answer: (piece: FilePiece) => void = () => undefined;
    asked.mockReturnValueOnce(new Promise((resolve) => (answer = resolve as never)));
    const dialog = await press('notes.txt');
    await userEvent.click(within(dialog).getByRole('button', { name: strings.common.close }));
    answer(text('one', { next: 3 }));
    await Promise.resolve();
    expect(asked).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('is nothing at all of a computer that shows no files', async () => {
    const dialog = await press('notes.txt', false);
    expect(asked).not.toHaveBeenCalled();
    expect(dialog).toHaveTextContent(strings.files.notShown);
    expect(within(dialog).queryByRole('button', { name: strings.files.again })).toBeNull();
  });
});

describe('what is shown', () => {
  it('is a picture, whole and then as large as it is', async () => {
    answers(image());
    await press('a.png');
    expect(await screen.findByRole('img', { name: '/work/a.png' })).toHaveAttribute('src', 'blob:picture');
    await userEvent.click(screen.getByRole('button', { name: strings.files.actualSize }));
    expect(screen.getByRole('button', { name: strings.files.wholePicture })).toHaveAttribute('data-actual');
  });

  it('is Markdown as it reads, with a way to its source, and its own files copy their path', async () => {
    answers(text('# Plan\n\nIn `src/app.ts`.', { path: '/work/plan.md' }));
    const dialog = await press('plan.md');
    expect(await within(dialog).findByRole('heading', { name: 'Plan', level: 1 })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: `${strings.bar.copyPath} src/app.ts` }));
    expect(copyText).toHaveBeenCalledWith('src/app.ts');

    await userEvent.click(within(dialog).getByRole('button', { name: strings.files.source }));
    expect(dialog).toHaveTextContent('# Plan');
  });

  it('copies the path the file was found at', async () => {
    answers(text('one'));
    const dialog = await press('notes.txt');
    await screen.findByText('one');
    await userEvent.click(within(dialog).getByRole('button', { name: strings.bar.copyPath }));
    expect(copyText).toHaveBeenCalledWith('/work/notes.txt');
  });

  it('says that a text is empty, or that a file cannot be shown', async () => {
    answers(text(''));
    await press('notes.txt');
    expect(await screen.findByText(strings.files.empty)).toBeInTheDocument();
    cleanup();
    answers({ path: '/work/a.zip', size: 9, modified: 7, kind: 'other' });
    await press('a.zip');
    expect(await screen.findByText(strings.files.otherKind)).toBeInTheDocument();
  });

  it('says why there is nothing, and asks again on Try again', async () => {
    answers(refusal('not_found'), text('there now'));
    const dialog = await press('notes.txt');
    expect(await screen.findByText(strings.files.missing)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: strings.bar.copyPath })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: strings.files.again }));
    expect(await screen.findByText('there now')).toBeInTheDocument();
  });

  it.each([
    ['forbidden', strings.files.denied],
    ['device_offline', strings.files.offline],
  ])('has words for %s', async (code, words) => {
    answers(refusal(code));
    const dialog = await press('notes.txt');
    await waitFor(() => expect(dialog).toHaveTextContent(words));
  });
});

describe('a picture in a reply', () => {
  it('is a file on the computer, and only its description where it is elsewhere', async () => {
    answers(refusal('not_found'));
    const { container } = render(
      <ShowsFiles sessionId="s1" offered>
        <Markdown text={'![shot](/work/shots/a.png) and ![logo](https://example.com/logo.png)'} />
      </ShowsFiles>,
    );
    expect(container.querySelector('img')).toBeNull();
    expect(container).toHaveTextContent('logo');
    await userEvent.click(screen.getByRole('button', { name: `${strings.files.show} /work/shots/a.png` }));
    expect(asked).toHaveBeenCalledWith('session.file', { session_id: 's1', path: '/work/shots/a.png' });
  });
});

describe('a text', () => {
  it('leaves out half a character at its end and the colours of a terminal', () => {
    expect(textIn(new TextEncoder().encode('好的').subarray(0, 4))).toBe('好');
    expect(textIn(new TextEncoder().encode('\x1b[32mok\x1b[0m\r\nnext'))).toBe('ok\nnext');
  });

  it('comes in pieces, the line that was named by itself', () => {
    const texts = (words: string, line: number | null) => piecesOf(words, line).map((piece) => piece.text);
    expect(texts('a\nb\nc', 2)).toEqual(['a\n', 'b\n', 'c\n']);
    expect(piecesOf('a\n\nc\n', 2).map((piece) => piece.isNamed)).toEqual([false, true, false]);
    expect(texts('a\nb', 9)).toEqual(['a\nb\n']);
    const long = Array.from({ length: 450 }, (_, at) => `line ${at + 1}\n`).join('');
    expect(piecesOf(long, 201).map((piece) => piece.lines)).toEqual([200, 1, 199, 50]);
    expect(texts(long, 320).join('')).toBe(long);
    expect(texts(`${long}line 451\n`, null).slice(0, 2)).toEqual(texts(long, null).slice(0, 2));
    expect([lineOf(':42-50'), lineOf('#L7'), lineOf('')]).toEqual([42, 7, null]);
  });

  it('reads as Markdown by its name, while it is not too long to lay out', () => {
    expect(readsAsMarkdown('/a/PLAN.MD', '# x')).toBe(true);
    expect(readsAsMarkdown('/a/plan.txt', '# x')).toBe(false);
    expect(readsAsMarkdown('/a/plan.md', 'x'.repeat(200_001))).toBe(false);
  });
});
