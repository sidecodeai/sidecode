import { useState } from 'react';

/** Sends one decision at a time, and says which option's is on its way. */
export function useBusyOption(): {
  busy: string | null;
  run: (optionId: string, send: () => Promise<void>) => Promise<void>;
} {
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (optionId: string, send: () => Promise<void>): Promise<void> => {
    if (busy !== null) return;
    setBusy(optionId);
    try {
      await send();
    } finally {
      setBusy(null);
    }
  };
  return { busy, run };
}
