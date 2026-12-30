/**
 * A81 — the list of past sessions behind `/resume`, as the field drives it. It stands where the command
 * list does and is used the same way: the field keeps the focus, Up and Down move the mark, Enter or a
 * press opens the session it is on, and Escape puts the list away until the words change.
 */
import { useCallback, useEffect, useId, useState, type KeyboardEvent, type RefObject } from 'react';
import { useStore } from 'zustand';
import type { PastSession, Session } from '../../protocol/types';
import { strings } from '../../strings';
import type { Offer } from './commands';
import type { FieldList } from './ComposerField';
import { pastQuery, pastSessionsFor, type PastSessions } from './pastSessions';

interface Options {
  session: Session;
  /** What a slash may name now; null while the field is not a command's. */
  offer: Offer | null;
  text: string;
  /** Has the keys while the list is open. */
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  /** The field holds what was sent before, which is not typed. */
  shut: boolean;
  /** Writes `/resume ` into the field, which is what taking its row does. */
  onAsk: () => void;
  /** The session is there to go to. */
  onOpen: (sessionId: string) => void;
  onFailed: (reason: string) => void;
}

type Shown = Pick<PastSessions, 'rows' | 'state' | 'hasMore' | 'opening'>;

export interface PastList extends FieldList, Shown {
  /** The words it was asked for; null while the draft does not look for a session. */
  words: string | null;
  isOpen: boolean;
  highlight: number;
  onHighlight: (index: number) => void;
  optionId: (index: number) => string;
  open: (row: PastSession) => void;
  loadMore: () => void;
  retry: () => void;
  /** `/resume` was sent: the marked session opens. Without one the list does, and is read again if it could not be. */
  onSend: () => void;
}

/** Before the store has heard of the words. */
const ASKING: Shown = { rows: [], state: 'loading', hasMore: false, opening: null };

export function usePastSessions({
  session,
  offer,
  text,
  fieldRef,
  shut,
  onAsk,
  onOpen,
  onFailed,
}: Options): PastList {
  // The conversation is the field's for its life (`Composer`).
  const [store] = useState(() => pastSessionsFor(session));
  const held = useStore(store);
  const words = !shut && offer?.can.includes('resume') ? pastQuery(text) : null;
  const [highlight, setHighlight] = useState(0);
  const [isAway, setIsAway] = useState(false);
  const [drawnFor, setDrawnFor] = useState(words);
  const listId = useId();

  if (drawnFor !== words) {
    setDrawnFor(words);
    setHighlight(0);
    setIsAway(false);
  }

  const isOpen = words !== null && !isAway;
  const { search, shut: shutList, loadMore, retry } = held;
  useEffect(() => {
    if (isOpen) search(words);
    else shutList();
  }, [isOpen, words, search, shutList]);
  useEffect(() => shutList, [shutList]);

  const shown = isOpen && held.query === words ? held : ASKING;
  const { rows, state, hasMore, opening } = shown;
  const at = Math.min(highlight, rows.length - 1);
  const marked = rows[at];

  const open = (row: PastSession): void => {
    held.open(row).then(
      (sessionId) => {
        if (sessionId !== null) onOpen(sessionId);
      },
      () => onFailed(strings.compose.pastOpenFailed),
    );
  };

  /** Round the ends as in the command list, but not past one that has more behind it. */
  const move = (by: 1 | -1): void => {
    const next = at + by;
    if (next >= rows.length - 1) loadMore();
    if (hasMore && (next < 0 || next >= rows.length)) return;
    setHighlight((next + rows.length) % rows.length);
  };

  /** An Enter that is still held took the row that opened the list, and chooses nothing in it. */
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>): boolean => {
    if (!isOpen) return false;
    if (e.key === 'Escape') setIsAway(true);
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (marked) move(e.key === 'ArrowDown' ? 1 : -1);
    } else if (e.key === 'Enter' && !e.shiftKey) {
      if (state === 'failed' && !marked) retry();
      else if (marked && !e.repeat) open(marked);
    } else return false;
    e.preventDefault();
    return true;
  };

  const optionId = useCallback((index: number) => `${listId}-past-${index}`, [listId]);

  return {
    words,
    isOpen,
    rows,
    state,
    hasMore,
    opening,
    highlight: at,
    onHighlight: setHighlight,
    listId,
    optionId,
    activeId: marked ? optionId(at) : undefined,
    open,
    loadMore,
    retry,
    onKeyDown,
    onSend: () => {
      if (words === null) onAsk();
      else if (marked) open(marked);
      else {
        setIsAway(false);
        if (state === 'failed') retry();
        // The press took the focus along, and the keys of the list are the field's.
        fieldRef.current?.focus();
      }
    },
  };
}
