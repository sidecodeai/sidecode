/**
 * A dialog or a menu over the page, whose keys are its own. The voice assistant's
 * panel is on the menus' sheet and is neither: the page goes on beside it for as
 * long as a call lasts.
 */
export const overlayOpen = (): boolean =>
  document.querySelector('[aria-modal="true"], .popover-panel:not(.live-panel)') !== null;
