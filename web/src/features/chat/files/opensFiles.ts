import { createContext, useContext } from 'react';
import type { FilePath } from '../filePath';

export type OpenFile = (file: FilePath) => void;

/**
 * Shows a file of the session's computer (A77). Nothing where there is no session to read it from,
 * as in a file that is itself being shown: there a file's name copies its path.
 */
export const OpensFiles = createContext<OpenFile | null>(null);

export const useOpensFiles = (): OpenFile | null => useContext(OpensFiles);
