/** How many dialogs are open over the page. */
let holds = 0;

/**
 * Holds the page still while a dialog is over it: it does not scroll, and nothing on it moves. The
 * bar it was scrolled with goes, and the room that bar took is kept clear as `--page-bar`
 * (tokens.css) for whatever is placed by the edge of the window. What this returns lets go again,
 * and the page is free once every dialog has.
 */
export function holdPage(): () => void {
  if (holds === 0) stopScrolling();
  holds += 1;
  return () => {
    holds -= 1;
    if (holds === 0) scrollAgain();
  };
}

function stopScrolling(): void {
  const page = document.documentElement;
  const beside = page.getBoundingClientRect().width;
  document.body.style.overflow = 'hidden';
  // Measured rather than taken from `innerWidth`, which a zoomed page rounds. A bar that lies over
  // the page took no room.
  const bar = page.getBoundingClientRect().width - beside;
  if (bar > 0) page.style.setProperty('--page-bar', `${bar}px`);
}

function scrollAgain(): void {
  document.body.style.overflow = '';
  document.documentElement.style.removeProperty('--page-bar');
}
