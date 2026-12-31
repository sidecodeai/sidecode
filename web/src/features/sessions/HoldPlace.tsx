import { Component, type RefObject } from 'react';
import { linesInSight, scrollerOf } from './listSight';

interface Props {
  list: RefObject<HTMLElement | null>;
}

/** A head or a row that was in sight before the page changed: where it stood, and whether it was open. */
interface Stood {
  line: Element;
  top: number;
  open: string | null;
}

/**
 * What the reader sees stays where it is while sessions come, go and change places. Of the browsers some
 * hold nothing, and some only the one line at the upper edge, with which they go to the top when it becomes
 * the newest session. This comes after them and goes by most of the lines in sight. It is a class because
 * nothing else is asked right before the page changes.
 */
export class HoldPlace extends Component<Props, object, Stood[]> {
  override getSnapshotBeforeUpdate(): Stood[] {
    const list = this.props.list.current;
    if (!list) return [];
    const stood = linesInSight(list).map((at) => ({ ...at, open: isOpen(at.line) }));
    // The list at the upper edge does this. Where a head is first in sight, what comes in under it shows.
    return list.contains(stood[0]?.line ?? null) ? stood : [];
  }

  override componentDidUpdate(_props: Props, _state: object, stood: Stood[]): void {
    const list = this.props.list.current;
    const moved = howFar(stood);
    if (list && Math.abs(moved) >= 1) scrollerOf(list).scrollTop += moved;
  }

  override render(): null {
    return null;
  }
}

const isOpen = (line: Element): string | null => line.getAttribute('aria-expanded');

/** How far most of the lines have moved, or the upper ones where it is a tie. */
function howFar(stood: readonly Stood[]): number {
  const moved = thoseToStay(stood).map(({ line, top }) => line.getBoundingClientRect().top - top);
  const agreeing = moved.map((by) => moved.filter((other) => Math.abs(other - by) < 1).length);
  return moved[agreeing.indexOf(Math.max(...agreeing))] ?? 0;
}

/**
 * Where a session was closed the lines over it are to stay, and the next session comes up into its place,
 * where a second press meets it. So it is with a head that was pressed: what is under it makes room. One
 * closed at the upper edge does not count, for a bar lies over that and nobody can press it there.
 */
function thoseToStay(stood: readonly Stood[]): readonly Stood[] {
  const isAsItWas = ({ line, open }: Stood): boolean => line.isConnected && isOpen(line) === open;
  const from = stood.findIndex(isAsItWas);
  const to = stood.findIndex((at, i) => i > from && !isAsItWas(at));
  return from < 0 ? [] : stood.slice(from, to < 0 ? undefined : to);
}
