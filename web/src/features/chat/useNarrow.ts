import { useMedia } from '../../lib/useMedia';

/** A phone's width, where the field always has a row of its own. */
export const useNarrow = (): boolean => useMedia('(max-width: 640px)');
