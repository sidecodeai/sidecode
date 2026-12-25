type End = 'first' | 'last';

/** Only the browser knows: nothing that is disabled, or not drawn, takes the focus. */
function takesFocus(el: HTMLElement): boolean {
  el.focus();
  if (document.activeElement !== el) return false;
  // Tab selects what is in a field, and a script's focus does not.
  if (el instanceof HTMLInputElement) el.select();
  return true;
}

/**
 * A box that scrolls is a stop as well, though its `tabIndex` is -1, where nothing in it is one:
 * the arrow keys scroll it from there, and a long text is read to its end no other way.
 */
const scrolls = (el: HTMLElement): boolean =>
  !el.hasAttribute('tabindex') && /auto|scroll/.test(getComputedStyle(el).overflow);

/** Puts the focus where Tab stops first, or last, in the element, itself included, if anywhere. */
function enter(el: HTMLElement, end: End): boolean {
  const isStop = el.tabIndex >= 0;
  const itself = (): boolean => (isStop || scrolls(el)) && takesFocus(el);
  const inside = (): boolean => {
    const children = [...el.children] as HTMLElement[];
    return (end === 'first' ? children : children.reverse()).some((child) => enter(child, end));
  };
  return end === 'first' && isStop ? itself() || inside() : inside() || itself();
}

/** The list a control in the dialog has open is drawn on the body, and comes after the dialog. */
function enterList(panel: HTMLElement): boolean {
  return [...panel.querySelectorAll('[aria-expanded="true"]')].some((control) => {
    const list = document.getElementById(control.getAttribute('aria-controls') ?? '');
    return list !== null && !panel.contains(list) && enter(list, 'first');
  });
}

/**
 * While nothing in the dialog can be pressed, it has the focus itself. It can take it no longer
 * than that: a press on its text would give it the focus too, and the arrow keys would no longer
 * scroll the text.
 */
function rest(panel: HTMLElement): void {
  panel.tabIndex = -1;
  panel.addEventListener('blur', () => panel.removeAttribute('tabindex'), { once: true });
  panel.focus({ preventScroll: true });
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
 * side of the panel, and passes the focus it gets on to the panel's other end; between them the
 * order is the browser's. They stand outside the panel, whose first control is still its own.
 */
export function keepTabIn(panel: HTMLElement): () => void {
  const go = (end: End): void => {
    if (!enter(panel, end)) rest(panel);
  };
  // From nowhere, when what had the focus is gone or was disabled under it.
  const isLeaving = (from: Node | null): boolean => from === null || panel.contains(from);

  const before = edge((from) => go(isLeaving(from) ? 'last' : 'first'));
  const after = edge((from) => {
    if (!isLeaving(from)) go('last');
    else if (!enterList(panel)) go('first');
  });

  // From the browser's own bar Tab comes to the page's first stop, which is behind the dialog, as
  // is all that comes before it in the document. What a script takes out of the dialog is let go:
  // it may be about to close.
  const onFocusIn = ({ target, relatedTarget }: FocusEvent): void => {
    const place = before.compareDocumentPosition(target as Node);
    const isBehind = (place & Node.DOCUMENT_POSITION_PRECEDING) !== 0;
    if (isBehind && !panel.contains(relatedTarget as Node | null)) go('first');
  };

  panel.before(before);
  panel.after(after);
  document.addEventListener('focusin', onFocusIn);
  // With nothing in it to press yet, the focus would still be on what opened the dialog.
  if (!panel.contains(document.activeElement)) go('first');
  return () => {
    document.removeEventListener('focusin', onFocusIn);
    before.remove();
    after.remove();
  };
}
