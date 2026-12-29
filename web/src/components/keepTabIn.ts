/** Only the browser knows: nothing that is disabled, or not drawn, takes the focus. */
function takesFocus(el: HTMLElement): boolean {
  el.focus();
  if (document.activeElement !== el) return false;
  // Tab selects what is in a field, and a script's focus does not.
  if (el instanceof HTMLInputElement) el.select();
  return true;
}

/**
 * Gives the focus to what takes none without a `tabindex`, which is lent to it until the focus has
 * moved on. Were the dialog to keep one, a press on its text would give it the focus too, and the
 * arrow keys would no longer scroll the text.
 */
function lendFocus(el: HTMLElement): boolean {
  const onBlur = (): void => {
    // Only the window has lost the focus, and without a `tabindex` it would not come back here.
    if (document.activeElement === el) return;
    el.removeEventListener('blur', onBlur);
    el.removeAttribute('tabindex');
  };
  el.tabIndex = -1;
  el.addEventListener('blur', onBlur);
  el.focus({ preventScroll: true });
  return document.activeElement === el;
}

/** A text too long for its box, which the arrow keys scroll while the box has the focus. */
const scrolls = (el: HTMLElement): boolean =>
  !el.hasAttribute('tabindex') &&
  el.scrollHeight > el.clientHeight &&
  /auto|scroll/.test(getComputedStyle(el).overflowY);

const within = (el: HTMLElement): HTMLElement[] => [...el.querySelectorAll<HTMLElement>('*')];

/**
 * Puts the focus on the first of these that is a stop, if there is one. A text that scrolls is one
 * as well where nothing in it is, or the keyboard would never come to the end of it.
 */
function enter(els: HTMLElement[]): boolean {
  return els.some((el) =>
    el.tabIndex >= 0 ? takesFocus(el) : scrolls(el) && (enter(within(el)) || lendFocus(el)),
  );
}

/** The list a control in the dialog has open is drawn on the body, and comes after the dialog. */
function openLists(panel: HTMLElement): HTMLElement[] {
  return [...panel.querySelectorAll('[aria-expanded="true"]')].flatMap((control) => {
    const list = document.getElementById(control.getAttribute('aria-controls') ?? '');
    return list && !panel.contains(list) ? [list, ...within(list)] : [];
  });
}

/** A stop that takes no room and is told to nobody. */
function edge(onFocus: (from: Node | null) => void): HTMLElement {
  const el = document.createElement('div');
  el.tabIndex = 0;
  el.setAttribute('aria-hidden', 'true');
  el.style.position = 'fixed';
  el.addEventListener('focus', (e) => onFocus(e.relatedTarget as Node | null));
  return el;
}

/**
 * Keeps Tab in a dialog, until what this returns is called. The browser would go on from the last
 * control to its own bar, and back from the first to the page behind. So an edge stands on either
 * side of the panel, and passes the focus it gets on into the panel; between them the order is the
 * browser's. They stand outside the panel, whose first control is still its own.
 */
export function keepTabIn(panel: HTMLElement): () => void {
  const forward = (): HTMLElement[] => [...within(panel), ...openLists(panel)];
  const backward = (): HTMLElement[] => within(panel).reverse();
  // To what the browser has passed over between there and the edge, if anything: Safari does not
  // stop at a text that scrolls, nor, by default, at any button. Or else round to the other end.
  // What `from` is in comes before it in the document, and is not on the way back.
  const go = (els: HTMLElement[], from: Node | null): void => {
    const next = els.slice(els.indexOf(from as HTMLElement) + 1).filter((el) => !el.contains(from));
    if (!enter(next) && !enter(els)) lendFocus(panel);
  };
  // From nowhere, when what had the focus is gone or was disabled under it.
  const isLeaving = (from: Node | null): boolean => from === null || panel.contains(from);

  const before = edge((from) => go(isLeaving(from) ? backward() : forward(), from));
  const after = edge((from) => go(isLeaving(from) ? forward() : backward(), from));

  // From the browser's own bar Tab comes to the page's first stop, which is behind the dialog, as
  // is all that comes before it in the document. What a script takes out of the dialog is let go:
  // it may be about to close.
  const onFocusIn = ({ target, relatedTarget }: FocusEvent): void => {
    const place = before.compareDocumentPosition(target as Node);
    const isBehind = (place & Node.DOCUMENT_POSITION_PRECEDING) !== 0;
    if (isBehind && !panel.contains(relatedTarget as Node | null)) go(forward(), null);
  };

  panel.before(before);
  panel.after(after);
  document.addEventListener('focusin', onFocusIn);
  // With nothing in it to press yet, the focus would still be on what opened the dialog.
  if (!panel.contains(document.activeElement)) go(forward(), null);
  return () => {
    document.removeEventListener('focusin', onFocusIn);
    before.remove();
    after.remove();
  };
}
