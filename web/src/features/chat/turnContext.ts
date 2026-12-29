import { createContext, useContext } from 'react';
import type { TurnUnderWay } from './turnUnderWay';

/**
 * The turn under way in the transcript a row is drawn in. Only a row whose step
 * has not ended reads it, so the end of a turn draws those again and no others.
 */
export const TurnContext = createContext<TurnUnderWay | null>(null);

export const useTurn = (): TurnUnderWay | null => useContext(TurnContext);
