/**
 * The composer's field grows with what it shows (`docs/DESIGN.md` § "The
 * composer"): its words, or while it has none its placeholder or the reply
 * suggested in its place, up to eight lines, past which it scrolls inside. While
 * they stand on one line the field shares it with the controls; once they do not
 * it takes a row of its own, so a placeholder too long for the room between them
 * is read whole and never cut.
 */
import { useEffect, useLayoutEffect, useState, type RefObject } from 'react';
import { useNarrow } from './useNarrow';

/** One line of the field at the app's own text size, as `composer.css` draws it. */
export const FIELD_LINE_PX = 22;
/** Past this many lines the field scrolls inside. */
export const FIELD_MAX_LINES = 8;
/** The least room worth writing in beside the controls, at that text size as well. */
const LEAST_ROOM_PX = 160;
/** What `composerBox.css` leaves between the first button and the field. */
const FIELD_INSET_PX = 3;
/** What `composerBox.css` leaves around the row of controls. */
const BOX_PADDING_PX = 4;

/** A83: the reply that stands over the empty field, with what takes it (`SuggestedReply.tsx`). */
const suggestionOver = (field: HTMLTextAreaElement): HTMLElement | null =>
  field.closest('.composer-box-field')?.querySelector<HTMLElement>('.suggestion-words') ?? null;

/** What the field shows: its words, or with none what stands in their place. */
const shownIn = (field: HTMLTextAreaElement): string =>
  field.value || (suggestionOver(field)?.textContent ?? field.placeholder);

/** The room that what takes a suggestion has behind its words. */
function roomBehind(field: HTMLTextAreaElement): number {
  const words = suggestionOver(field);
  const take = words?.nextElementSibling;
  if (!words || !take) return 0;
  return take.getBoundingClientRect().right - words.getBoundingClientRect().right;
}

/** One line of the field as it stands: larger text makes it taller. */
const lineOf = (field: HTMLTextAreaElement): number =>
  Number.parseFloat(getComputedStyle(field).lineHeight) || FIELD_LINE_PX;

/**
 * How tall some words stand in the field at a width. Browsers disagree on
 * whether a placeholder counts in `scrollHeight`, and the field cannot be asked
 * about a width it does not have, so the words of a twin are measured — same
 * class, same place, no scroll bar — that exists only for the measurement.
 */
function heightAt(field: HTMLTextAreaElement, words: string, width: string): number {
  const twin = document.createElement('textarea');
  twin.className = field.className;
  twin.rows = field.rows;
  twin.value = words;
  twin.tabIndex = -1;
  twin.setAttribute('aria-hidden', 'true');
  Object.assign(twin.style, {
    position: 'absolute',
    visibility: 'hidden',
    overflow: 'hidden',
    height: 'auto',
    width,
  });
  field.after(twin);
  const height = twin.scrollHeight;
  twin.remove();
  return height;
}

/** How tall what the field shows stands across the whole of its width. */
function heightOf(field: HTMLTextAreaElement): number {
  const suggestion = suggestionOver(field);
  // Cut at two lines and in a place of its own, so as it stands it is as tall as the field has to be.
  if (suggestion) return Math.max(suggestion.offsetHeight, lineOf(field));
  // A scroll bar that takes room has narrowed the field's own words already.
  if (field.value === '' || field.offsetWidth > field.clientWidth) {
    return heightAt(field, shownIn(field), getComputedStyle(field).width);
  }
  field.style.height = 'auto';
  return field.scrollHeight;
}

/**
 * Sizes the field to its words, or with none to its placeholder. It has a scroll
 * bar only where it can grow no taller: one that came sooner, for the instant the
 * field is behind what it shows, would wrap that into more lines than the field
 * was measured for, and so be there for good.
 */
export function fitField(field: HTMLTextAreaElement): void {
  const line = lineOf(field);
  const most = FIELD_MAX_LINES * line;
  const { scrollTop } = field;
  const atEnd = field.scrollHeight - field.clientHeight - scrollTop < line;
  const height = heightOf(field);
  field.style.height = `${Math.min(height, most)}px`;
  // In a low window the stylesheet stops it before its eight lines.
  const stop = Math.min(most, Number.parseFloat(getComputedStyle(field).maxHeight) || most);
  const scrolls = height > stop;
  field.style.overflowY = scrolls ? 'auto' : 'hidden';
  // Beside the bar the words take more lines; an end that was in sight stays in sight.
  if (scrolls) field.scrollTop = atEnd ? field.scrollHeight : scrollTop;
}

/**
 * Whether what the field shows stands on one line in the room between the first
 * button and whatever follows the field. That room is the same column of the box
 * in both of its shapes, so the answer never depends on the one it is in, and
 * the two cannot take turns.
 */
function fitsBeside(box: HTMLElement, field: HTMLTextAreaElement): boolean {
  const words = shownIn(field);
  // A box with no width is not laid out: a page still hidden, or a test's.
  if (words === '' || box.clientWidth === 0) return true;
  if (words.includes('\n')) return false;
  const lead = box.querySelector('.composer-box-lead');
  const next = box.querySelector('.composer-box-options, .composer-box-trail');
  if (!lead || !next) return true;
  const room =
    next.getBoundingClientRect().left -
    lead.getBoundingClientRect().right -
    FIELD_INSET_PX -
    roomBehind(field);
  const line = lineOf(field);
  // More characters than pixels cannot fit, so a long draft is not measured.
  if (room < (line / FIELD_LINE_PX) * LEAST_ROOM_PX || words.length > room) return false;
  return heightAt(field, words, `${room}px`) < 1.5 * line;
}

/**
 * How far the glass stands over its row of controls. The last cell of that row is
 * as tall as the row itself (`composer.css`).
 */
function riseOf(box: HTMLElement): number {
  const row = box.querySelector<HTMLElement>('.composer-box-trail')?.offsetHeight ?? 0;
  return Math.max(0, box.clientHeight - row - 2 * BOX_PADDING_PX);
}

interface Options {
  boxRef: RefObject<HTMLElement | null>;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  text: string;
  placeholder: string;
  /** A dictated write asks for its newest line to be on screen; granting it clears this. */
  followTailRef: RefObject<boolean>;
}

/**
 * Keeps the field as tall as what it shows and says whether it needs a row of
 * its own, which on a phone it always has. Both follow the words, the width of
 * the window and that of the controls beside it. The box is told how far it
 * stands over that row, which its lists have to clear (`--rise`,
 * `composerWord.css`). A resize is answered in the next frame, because changing
 * the box inside its own observer is a loop.
 */
export function useFieldFit({
  boxRef,
  fieldRef,
  text,
  placeholder,
  followTailRef,
}: Options): boolean {
  const narrow = useNarrow();
  const [wraps, setWraps] = useState(false);
  const expanded = narrow || wraps;

  useLayoutEffect(() => {
    const box = boxRef.current;
    const field = fieldRef.current;
    if (!box || !field) return;
    const needsRow = !fitsBeside(box, field);
    setWraps(needsRow);
    // The shape is about to change, and all this runs again in the new one.
    if (!narrow && needsRow !== wraps) return;
    fitField(field);
    if (!followTailRef.current) return;
    followTailRef.current = false;
    // Set, never animated: the words are read as they come.
    field.scrollTop = field.scrollHeight;
  }, [boxRef, fieldRef, followTailRef, text, placeholder, narrow, wraps]);

  useEffect(() => {
    const box = boxRef.current;
    const field = fieldRef.current;
    if (!box || !field || typeof ResizeObserver === 'undefined') return;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        setWraps(!fitsBeside(box, field));
        fitField(field);
        box.style.setProperty('--rise', `${riseOf(box)}px`);
      });
    });
    observer.observe(box);
    for (const part of box.querySelectorAll('.composer-box-options, .composer-box-trail')) {
      observer.observe(part);
    }
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [boxRef, fieldRef]);

  return expanded;
}
