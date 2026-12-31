import { useState, type ReactNode } from 'react';
import { ConfirmDialog } from '../../components/Modal';
import { dotTone } from '../../components/dotTone';
import type { Device, Session } from '../../protocol/types';
import { useSessions } from '../../stores/sessions';
import { strings } from '../../strings';
import { closeFailure, closeQuestion, offersClose } from './close';

export interface CloseSession {
  /** Absent for a session that cannot be closed from here. */
  close?: () => void;
  /** The question, while it is asked. */
  dialog: ReactNode;
  /** Whether it is asked, or a Close is on its way, whose refusal would be read in it. */
  pending: boolean;
}

/**
 * Close, as a session's row and its conversation's "…" both offer it, by the rules in `close.ts`:
 * it asks first where a terminal holds the session or the agent is at work, and otherwise closes at
 * once. The page stays where it is: the conversation can still be read, and writing to it brings it
 * back.
 */
export function useCloseSession(session: Session, device: Device | null): CloseSession {
  const close = useSessions((s) => s.close);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (device === null || !offersClose(session, device)) {
    // The question goes with what it was about, and does not come back by itself when that does.
    if (asking) setAsking(false);
    return { dialog: null, pending: false };
  }

  const working = dotTone(session.state, session.control, device.online) === 'working';
  const question = closeQuestion(session, device.name, working);

  const run = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await close(session);
      setAsking(false);
    } catch (err) {
      // A session closed at once has no dialog up yet for the refusal to be read in.
      setError(closeFailure(err));
      setAsking(true);
    } finally {
      setBusy(false);
    }
  };

  const ask = (): void => {
    if (busy) return;
    if (question.length === 0) {
      void run();
      return;
    }
    setError(null);
    setAsking(true);
  };

  return {
    close: ask,
    dialog: (
      <ConfirmDialog
        open={asking}
        title={strings.sessions.closeTitle}
        body={question}
        confirmLabel={strings.sessions.close}
        danger
        busy={busy}
        error={error}
        onClose={() => setAsking(false)}
        onConfirm={() => void run()}
      />
    ),
    pending: asking || busy,
  };
}
