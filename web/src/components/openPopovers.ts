import { createContext, useCallback, useContext, useLayoutEffect, useState } from 'react';

type Count = (by: 1 | -1) => void;

/** Given around popovers that open over something else, which has to know while one is there. */
export const OpenPopoversContext = createContext<Count | null>(null);

/**
 * Whether any popover inside an `OpenPopoversContext` is open, and what to give to that. They are counted, since
 * the keyboard can open one while another is.
 */
export function useOpenPopovers(): [isAnyOpen: boolean, count: Count] {
  const [open, setOpen] = useState(0);
  const count = useCallback<Count>((by) => setOpen((now) => now + by), []);
  return [open > 0, count];
}

/** A popover's own part in it. What is around it knows before the panel is painted, or painted no more. */
export function useCountedOpen(isOpen: boolean): void {
  const count = useContext(OpenPopoversContext);
  useLayoutEffect(() => {
    if (!isOpen || !count) return;
    count(1);
    return () => count(-1);
  }, [isOpen, count]);
}
