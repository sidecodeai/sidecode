import { useRef, type ReactNode } from 'react';
import { EdgeFade } from '../../components/EdgeFade';
import { Loading } from '../../components/Loading';
import { useDockInset } from './useDockInset';

interface Props {
  header: ReactNode;
  /** There is nothing of the conversation to show yet, or not even whether there is one. */
  awaited: boolean;
  /** What the page has to say over the composer: a strip each (`DockNotice`), or nothing. */
  notices?: ReactNode;
  composer?: ReactNode;
  /** The transcript. */
  children?: ReactNode;
}

/**
 * The conversation's column. The transcript fills it from edge to edge, fades
 * at both ends, and the header and the dock float over the fades. The header
 * comes first in the page, so the keyboard and a screen reader still reach it
 * before the transcript; `frame.css` says which lies over which.
 */
export function ChatFrame({ header, awaited, notices, composer, children }: Props) {
  const main = useRef<HTMLDivElement>(null);
  const dock = useRef<HTMLDivElement>(null);
  useDockInset(dock, main);

  return (
    <div className="chat-main" ref={main}>
      {header}
      {/* One wait, from an address that may lead nowhere to the first of its rows. */}
      {awaited ? <Loading quiet={notices !== undefined} /> : null}
      {children}
      <EdgeFade edge="top" />
      <EdgeFade edge="bottom" />
      <div className="chat-dock" ref={dock}>
        <div className="dock-notices">{notices}</div>
        {composer}
      </div>
    </div>
  );
}
