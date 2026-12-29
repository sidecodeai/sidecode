/**
 * Where a popover panel goes, in viewport coordinates.
 *
 * The panel is rendered in a portal on `document.body`, so it is placed against
 * the viewport rather than against its trigger. That is what keeps it out of
 * every `overflow: hidden` list surface and every scrolling pane it sits in.
 */

export type Align = 'start' | 'end';
export type Side = 'top' | 'bottom';

/** Gap between the trigger and the panel, and the margin kept to the viewport. */
const GAP = 6;
const EDGE = 8;

export interface Placement {
  left: number;
  /** Exactly one of the two is a number; the other side is left unset. */
  top: number | null;
  bottom: number | null;
}

export interface Viewport {
  width: number;
  height: number;
}

/**
 * The window as far as a panel in it can be seen. A scroll bar that takes room at
 * its side is left out, which `innerWidth` counts in. The height is the larger of
 * two, for a panel is placed in the whole window: once a phone's address bar has
 * slid away the root's `clientHeight` is still the lower one from before, and while
 * an iPhone shows the page enlarged, as it does to type in a field of small letters,
 * `innerHeight` is that of the part on screen.
 */
export const visibleWindow = (): Viewport => ({
  width: document.documentElement.clientWidth,
  height: Math.max(document.documentElement.clientHeight, window.innerHeight),
});

/**
 * Whether the window shows nothing of a panel's button: a scroll has taken it over
 * the upper edge or under the lower one, or it is not drawn at all. The panel is not
 * left open then. Alone it would lie over the bar at the top, cut by the edge.
 */
export function isOutOfWindow(button: HTMLElement | null): boolean {
  if (!button) return false;
  const { top, bottom } = button.getBoundingClientRect();
  return bottom <= 0 || top >= visibleWindow().height;
}

/** A point in viewport coordinates: where a pointer was, or where a row ends. */
export interface Point {
  x: number;
  y: number;
}

/**
 * Anchors the panel to `trigger`, flipping to the other side only when the
 * asked-for one cannot hold the panel and the other one can hold more of it,
 * and keeping the panel inside the viewport horizontally.
 */
export function placementFor(
  trigger: DOMRect,
  panel: { width: number; height: number },
  viewport: Viewport,
  align: Align,
  side: Side,
): Placement {
  const below = viewport.height - trigger.bottom - GAP - EDGE;
  const above = trigger.top - GAP - EDGE;

  let placeBelow = side === 'bottom';
  if (placeBelow && panel.height > below && above > below) placeBelow = false;
  else if (!placeBelow && panel.height > above && below > above) placeBelow = true;

  const left = Math.min(
    Math.max(align === 'start' ? trigger.left : trigger.right - panel.width, EDGE),
    Math.max(EDGE, viewport.width - panel.width - EDGE),
  );

  return {
    left: Math.round(left),
    top: placeBelow ? Math.round(trigger.bottom + GAP) : null,
    bottom: placeBelow ? null : Math.round(viewport.height - trigger.top + GAP),
  };
}

/** Where a tooltip goes beside its trigger: to its right or under it. */
export type TooltipSide = 'right' | 'bottom';

/**
 * Puts a tooltip beside its trigger, centred on it across that side — to its
 * right, or under it — and slid back inside the viewport where it would leave
 * it, which a tooltip under a button at the window's edge would.
 */
export function placementBeside(
  trigger: DOMRect,
  tip: { width: number; height: number },
  viewport: Viewport,
  side: TooltipSide,
): { left: number; top: number } {
  const keep = (start: number, size: number, room: number): number =>
    Math.min(Math.max(start, EDGE), Math.max(EDGE, room - size - EDGE));
  if (side === 'right') {
    return {
      left: Math.round(keep(trigger.right + GAP, tip.width, viewport.width)),
      top: Math.round(keep(trigger.top + (trigger.height - tip.height) / 2, tip.height, viewport.height)),
    };
  }
  return {
    left: Math.round(keep(trigger.left + (trigger.width - tip.width) / 2, tip.width, viewport.width)),
    top: Math.round(keep(trigger.bottom + GAP, tip.height, viewport.height)),
  };
}

/**
 * Opens a context menu's corner at `point`, as a native one does: below it and
 * to its right, flipping above only when the space below cannot hold the panel
 * and the space above holds more of it, and kept inside the viewport
 * horizontally.
 */
export function placementAt(
  point: Point,
  panel: { width: number; height: number },
  viewport: Viewport,
): Placement {
  const below = viewport.height - point.y - EDGE;
  const above = point.y - EDGE;
  const placeBelow = !(panel.height > below && above > below);

  const left = Math.min(
    Math.max(point.x, EDGE),
    Math.max(EDGE, viewport.width - panel.width - EDGE),
  );

  return {
    left: Math.round(left),
    top: placeBelow ? Math.round(point.y) : null,
    bottom: placeBelow ? null : Math.round(viewport.height - point.y),
  };
}
