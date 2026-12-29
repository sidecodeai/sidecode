import { act, fireEvent, screen } from '@testing-library/react';
import { vi } from 'vitest';
import { strings } from '../src/strings';

/** What a file of this disk holds, as the app sends it. */
export const contentOf = (name: string): string => btoa(name);

/** Picks files of this disk in the dialog the plus opens. */
export const pick = (...names: string[]) =>
  fireEvent.change(screen.getByLabelText(strings.compose.attach, { selector: 'input' }), {
    target: { files: names.map((name) => new File(['hi'], name, { type: 'text/plain' })) },
  });

/**
 * A disk that hands over a file when it is told to, as a network drive or a cloud folder does in its
 * own time. It stands in for the browser's `FileReader` until `vi.unstubAllGlobals`.
 */
export function slowDisk() {
  const reads: Reader[] = [];

  class Reader {
    name = '';
    result: string | null = null;
    error: Error | null = null;
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;

    readAsDataURL(file: File): void {
      this.name = file.name;
      reads.push(this);
    }
  }
  vi.stubGlobal('FileReader', Reader);

  const readOf = (name: string): Reader => {
    const read = reads.find((one) => one.name === name);
    if (read === undefined) throw new Error(`nobody has asked for ${name}`);
    return read;
  };

  return {
    /** The file has been read. */
    hands: (name: string) =>
      act(async () => {
        const read = readOf(name);
        read.result = `data:text/plain;base64,${contentOf(name)}`;
        read.onload?.();
      }),
    /** It cannot be read. */
    loses: (name: string) => act(async () => readOf(name).onerror?.()),
  };
}
