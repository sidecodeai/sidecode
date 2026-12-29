/**
 * jsdom lays nothing out, so no line in it ends inside a word. A test that is about that says
 * which words one would end inside of, for as long as nothing keeps them whole.
 */
import { vi } from 'vitest';

const LINE = 20;

/** `vi.restoreAllMocks()` takes it away. */
export function linesEndInside(...words: string[]): void {
  vi.spyOn(Range.prototype, 'getClientRects').mockImplementation(function rects(this: Range) {
    const kept = this.startContainer.parentElement?.closest('.word-whole');
    const lines = words.includes(this.toString()) && !kept ? 2 : 1;
    return Array.from({ length: lines }, (_, line) => new DOMRect(0, line * LINE, 80, 15)) as unknown as DOMRectList;
  });
}
