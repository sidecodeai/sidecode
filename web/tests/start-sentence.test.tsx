/**
 * The sentence that says where a new session starts (`StartSentence.tsx`): both
 * names are written out while the line has room, then folders give way in the
 * middle of the path, and only then does the sentence take a second line.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { devices } from '../mock/fixtures';
import { pathForms } from '../src/features/sessions/start/pathForms';
import { StartSentence } from '../src/features/sessions/start/StartSentence';
import type { StartFolder } from '../src/features/sessions/start/useStartFolder';
import { stringTables } from '../src/strings';
import { resized, stubResizeObserver } from './resizes';

describe('the shorter forms of a path', () => {
  it.each([
    ['~/dev/orbit/web', ['~/dev/orbit/web', '~/dev/…/web', '~/…/web']],
    ['/srv/apps/api', ['/srv/apps/api', '/srv/…/api', '/…/api']],
    ['~/web', ['~/web']],
    ['~', ['~']],
    ['/', ['/']],
    // A slash typed at the end adds no folder.
    ['~/dev/web/', ['~/dev/web', '~/…/web']],
  ])('of %s keep where it begins and what it ends in', (path, forms) => {
    expect(pathForms(path)).toEqual(forms);
  });
});

describe('the sentence', () => {
  const LONG = '/Users/me/dev/clients/orbit/services/ingest';
  /** Letters the path has room for beside the rest of the sentence, and on a line of its own. */
  let room = { beside: 80, alone: 80 };

  beforeEach(() => {
    room = { beside: 80, alone: 80 };
    vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockImplementation(function (this: Element) {
      return this.textContent.length;
    });
    vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
      return this.closest('[data-tight]') ? room.alone : room.beside;
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const folderAt = (path: string | null): StartFolder => ({
    path,
    recent: [],
    probe: { status: 'exists', git: null },
  });
  const sentence = (path: string | null = LONG) => (
    <StartSentence
      device={devices[0]!}
      online={devices}
      folder={folderAt(path)}
      disabled={false}
      onBrowse={() => undefined}
    />
  );
  const line = () => document.querySelector<HTMLElement>('.start-sentence')!;

  it('says both names in full where there is room', () => {
    render(sentence());
    expect(line()).toHaveTextContent('Starting on mac-studio-office in ~/dev/clients/orbit/services/ingest');
    expect(line()).not.toHaveAttribute('data-tight');
  });

  it.each([
    [30, '~/dev/clients/orbit/…/ingest'],
    [24, '~/dev/clients/…/ingest'],
    [12, '~/…/ingest'],
  ])('drops only as many folders as %i letters of room ask for', (beside, path) => {
    room = { beside, alone: 80 };
    render(sentence());
    expect(line()).toHaveTextContent(`Starting on mac-studio-office in ${path}`);
    expect(line()).not.toHaveAttribute('data-tight');
  });

  it('takes a second line before it cuts a name, with the path as whole as that line allows', () => {
    room = { beside: 4, alone: 30 };
    render(sentence());
    expect(line()).toHaveAttribute('data-tight');
    expect(line()).toHaveTextContent('Starting on mac-studio-office in ~/dev/clients/orbit/…/ingest');
  });

  it('says more again when the room comes back', async () => {
    stubResizeObserver();
    room = { beside: 4, alone: 12 };
    render(sentence());
    expect(line()).toHaveTextContent('~/…/ingest');

    room = { beside: 80, alone: 80 };
    resized(line());
    await waitFor(() => expect(line()).toHaveTextContent('~/dev/clients/orbit/services/ingest'));
    expect(line()).not.toHaveAttribute('data-tight');
  });

  it('writes the next folder where the last one stood', () => {
    room = { beside: 24, alone: 80 };
    const { rerender } = render(sentence());
    rerender(sentence('/Users/me/dev/web'));
    expect(line()).toHaveTextContent('Starting on mac-studio-office in ~/dev/web');
  });

  it('keeps the whole path for the pointer and for a screen reader', () => {
    room = { beside: 12, alone: 12 };
    render(sentence());
    expect(screen.getByTitle(LONG)).toHaveTextContent('~/…/ingest');
    expect(
      screen.getByRole('button', { name: 'Folder, ~/dev/clients/orbit/services/ingest' }),
    ).toBeInTheDocument();
  });

  // It is drawn in two halves, cut before the folder.
  it('names the computer before the folder in every language', () => {
    for (const { start } of Object.values(stringTables)) {
      expect(start.lead.split(/\{(\w)\}/).filter((_, i) => i % 2 === 1)).toEqual(['a', 'b']);
    }
  });
});
