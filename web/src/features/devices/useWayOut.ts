/**
 * The key that leaves a shell. Every other one is the shell's, Tab and Escape
 * among them, so without it somebody who has the keyboard alone would not get
 * from the terminal to the rest of its page (`docs/DESIGN.md` § "The terminal").
 */
import { useEffect, type RefObject } from 'react';
import { overlayOpen } from '../../lib/overlayOpen';

/** Ctrl+F11: no browser has it for itself, nor macOS, which has Ctrl with F2 to F8. */
export const isWayOut = (e: KeyboardEvent): boolean =>
  e.key === 'F11' && e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey;

/**
 * From the shell to the first control of its `page`, and from anywhere else back
 * into the shell; null while there is none to go to. The emulator lets the key
 * pass (`useTerminal`), so it comes to the document from either side.
 */
export function useWayOut(page: RefObject<HTMLElement | null>, enterShell: (() => void) | null): void {
  useEffect(() => {
    if (enterShell === null) return;
    const onKey = (e: KeyboardEvent): void => {
      if (!isWayOut(e) || overlayOpen()) return;
      e.preventDefault();
      if (e.repeat) return;
      const isInShell = document.activeElement?.closest('.terminal-view') != null;
      if (isInShell) page.current?.querySelector<HTMLElement>('a[href], button')?.focus();
      else enterShell();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [page, enterShell]);
}
