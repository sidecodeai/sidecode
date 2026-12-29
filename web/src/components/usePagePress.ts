import { useEffect, useRef } from 'react';

/**
 * While `active`, hands every press on the page to `onPress`, which looks at where it landed. It is
 * heard from the pointer, since a button that cannot be pressed keeps every mouse event to itself:
 * a mouse or a pen as it goes down, and a finger as it is lifted, for one that goes down may be about
 * to scroll, and then the browser takes it (`pointercancel`). A finger that was down before is not
 * counted: it may be the one that held a row until its menu opened. The mouse event is for a press
 * without a pointer, as assistive technology makes one. One press may be handed over twice.
 */
export function usePagePress(active: boolean, onPress: (press: MouseEvent) => void): void {
  const latest = useRef(onPress);
  useEffect(() => {
    latest.current = onPress;
  });

  useEffect(() => {
    if (!active) return;
    const fingers = new Set<number>();
    const press = (e: MouseEvent): void => latest.current(e);
    const onDown = (e: PointerEvent): void => {
      if (e.pointerType === 'touch') fingers.add(e.pointerId);
      else press(e);
    };
    const onUp = (e: PointerEvent): void => {
      if (fingers.delete(e.pointerId)) press(e);
    };
    const onTaken = (e: PointerEvent): void => {
      fingers.delete(e.pointerId);
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('pointerup', onUp);
    document.addEventListener('pointercancel', onTaken);
    document.addEventListener('mousedown', press);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('pointerup', onUp);
      document.removeEventListener('pointercancel', onTaken);
      document.removeEventListener('mousedown', press);
    };
  }, [active]);
}
