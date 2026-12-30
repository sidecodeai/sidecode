/**
 * What a menu owes the keyboard, for every panel of `role="menu"` the app
 * draws (`ContextMenu`, the account menu, a conversation's): it opens with
 * focus on its first item, the arrow keys move between the enabled items and
 * round the ends, and Home and End go to the first and the last. Leaving it —
 * Escape, Tab — is the owner's, which knows where focus goes back to. The lists
 * of the composer's words (`ChoiceList`) move the same way.
 */

/** A menu's items that can take focus: links, and the ones that are switched on and off, included. */
const MENU_ITEM = '[role^="menuitem"]:not(:disabled)';

/** Puts focus on a menu's first item. */
export function focusFirstItem(panel: HTMLElement | null): void {
  panel?.querySelector<HTMLElement>(MENU_ITEM)?.focus({ preventScroll: true });
}

/**
 * Moves focus for an arrow key, Home or End, and says whether the key was one of those. While none of
 * the items has focus, the arrow keys begin at the one that is selected, or at the end they come from.
 * `selector`: which of the panel's elements are its items.
 */
export function moveMenuFocus(
  e: { key: string; preventDefault: () => void },
  panel: HTMLElement | null,
  selector = MENU_ITEM,
): boolean {
  const items = [...(panel?.querySelectorAll<HTMLElement>(selector) ?? [])];
  if (items.length === 0) return false;
  const current = items.findIndex((item) => item === document.activeElement);
  const selected = items.findIndex((item) => item.ariaSelected === 'true');
  const begin = (end: number): number => (selected < 0 ? end : selected);
  let next: number;
  switch (e.key) {
    case 'ArrowDown':
      next = current < 0 ? begin(0) : (current + 1) % items.length;
      break;
    case 'ArrowUp':
      next = current < 0 ? begin(items.length - 1) : (current + items.length - 1) % items.length;
      break;
    case 'Home':
      next = 0;
      break;
    case 'End':
      next = items.length - 1;
      break;
    default:
      return false;
  }
  e.preventDefault();
  items[next]?.focus();
  return true;
}
