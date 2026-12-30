/**
 * Whether a press, a key's included, landed in a dialog that is over `element`: one it is not in.
 * Every dialog is on the body, so to a panel that closes on a press outside it a
 * dialog opened from it is outside too, and closing would take the dialog away
 * in the middle of the press. The answer is in the way the press came, since
 * what was pressed may be gone from the page before the document hears of it.
 */
export function pressedInDialogOver(element: Element | null, press: Event): boolean {
  const dialog = press
    .composedPath()
    .find((node) => node instanceof Element && node.classList.contains('overlay'));
  return dialog instanceof Element && !dialog.contains(element);
}
