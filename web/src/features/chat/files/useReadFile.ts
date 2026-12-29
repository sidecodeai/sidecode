import { useCallback, useEffect, useState } from 'react';
import { errorText } from '../../../lib/errors';
import { RequestError } from '../../../lib/ws';
import { strings } from '../../../strings';
import { readFile, readOn, type ReadFile } from './readFile';

/** Why there is nothing to see, or no more of it. */
export interface Refusal {
  words: string;
  /** Asking once more can come to something else. */
  mayChange: boolean;
}

export type Reading =
  /** `progress`: how many hundredths of a large image are here. */
  | { state: 'reading'; progress: number | null }
  /** `halt`: why a long text could not be read on. */
  | { state: 'read'; file: ReadFile; halt: Refusal | null }
  | { state: 'refused'; why: Refusal };

export interface FileReader {
  reading: Reading;
  /** Asks once more for what was refused: the file, or what follows of it. */
  again: () => void;
  /** Reads the next stretch of a text, until the signal says to stop. */
  goOn: (signal: AbortSignal) => void;
}

const READING: Reading = { state: 'reading', progress: null };

/**
 * Reads the file while it is shown, and stops asking for more of it once it is not. A computer that
 * does not show files is asked for nothing.
 */
export function useReadFile(sessionId: string, path: string, line: number | null, offered: boolean): FileReader {
  const [reading, setReading] = useState<Reading>(READING);
  const [asked, setAsked] = useState(0);

  useEffect(() => {
    if (!offered) return;
    const left = new AbortController();
    const show = (now: Reading) => {
      if (!left.signal.aborted) setReading(now);
    };
    readFile({ sessionId, signal: left.signal }, path, line, (progress) => show({ state: 'reading', progress })).then(
      (file) => show({ state: 'read', file, halt: null }),
      (error: unknown) => show({ state: 'refused', why: refusal(error) }),
    );
    return () => left.abort();
  }, [sessionId, path, line, offered, asked]);

  const again = useCallback(() => {
    if (reading.state === 'read') {
      setReading({ ...reading, halt: null });
    } else {
      setReading(READING);
      setAsked((times) => times + 1);
    }
  }, [reading]);

  const file = reading.state === 'read' ? reading.file : null;
  const goOn = useCallback(
    (signal: AbortSignal) => {
      if (file === null) return;
      const show = (now: Reading) => {
        if (!signal.aborted) setReading(now);
      };
      readOn({ sessionId, signal }, file).then(
        (more) => show({ state: 'read', file: more, halt: null }),
        (error: unknown) => show({ state: 'read', file, halt: refusal(error) }),
      );
    },
    [sessionId, file],
  );
  return { reading: offered ? reading : notOffered(), again, goOn };
}

const notOffered = (): Reading => ({
  state: 'refused',
  why: refusal(new RequestError({ code: 'unsupported', message: '' })),
});

function refusal(error: unknown): Refusal {
  const code = error instanceof RequestError ? error.code : '';
  return { words: inWords(code) ?? errorText(error, strings.files.failed), mayChange: code !== 'unsupported' };
}

function inWords(code: string): string | undefined {
  const { missing, denied, notShown, offline, failed } = strings.files;
  const sentences: Record<string, string> = {
    not_found: missing,
    forbidden: denied,
    unsupported: notShown,
    device_offline: offline,
    // It was being written both times.
    conflict: failed,
    // It is shorter by now than what was read of it.
    bad_request: failed,
    internal: failed,
  };
  return sentences[code];
}
