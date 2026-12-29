/**
 * A29 — the polish of what was dictated into a draft: whether it is wanted and
 * allowed, what the model is asked, and the way back to the spoken words. The
 * run itself is `useDictationJobs`', so it survives the composer; a send, an
 * edit or a new dictation drops it, and an answer that finds the draft changed
 * is dropped too — the words on screen are the person's, not a late model's.
 */
import { useCallback, useEffect, useState } from 'react';
import type { PolishContextItem } from '../../protocol/types';
import { declinePolish, useConsent, usePolishDeclined } from '../../stores/aiConsent';
import { useAuth } from '../../stores/auth';
import { jobOf, useDictationJobs, type PolishPlan } from '../../stores/dictationJobs';
import { useDrafts } from '../../stores/drafts';
import { useSettings } from '../../stores/settings';
import { useProviderNames } from '../consent/providerNames';
import type { DictationMode } from '../voice/dictationMode';
import { canPolish, undoPolished, type PolishSpan } from '../voice/polish';

/** How long the one line about a failed polish stays before it goes away. */
const POLISH_FAILED_MS = 5_000;

interface Options {
  draftKey: string;
  /** This gateway has a polish model, so the setting can take effect. */
  offered: boolean;
  /** The conversation the model is given, read when a dictation ends. */
  context: (() => PolishContextItem[]) | undefined;
}

/** A65: the permission the first polish waits for. */
export interface PolishAsk {
  open: boolean;
  close: () => void;
  onAgreed: () => void;
  onDeclined: () => void;
}

export interface DraftPolish {
  /** What the model is asked about a dictation that ends now; null when it is not polished. */
  plan: () => PolishPlan | null;
  /** The words a dictation just left go to the model, or wait for the permission. */
  start: (span: PolishSpan, mode: DictationMode) => void;
  /** Put the dictated words back, and take the note away with them. */
  undo: () => void;
  /** An edit is the person taking the words back: the run and its note go. */
  drop: () => void;
  ask: PolishAsk;
}

export function useDraftPolish({ draftKey: key, offered, context }: Options): DraftPolish {
  // The reader's own choices. The gateway only says whether it can polish.
  const chosen = useSettings((s) => s.polishEnabled);
  const model = useSettings((s) => s.polishModel);
  const strength = useSettings((s) => s.polishStrength);
  /**
   * A65: nothing goes to the polish model until this browser holds the account's
   * permission for the provider the gateway names now. When the account's polish
   * is on but this browser never agreed to it, it asks once a dictation's words
   * are in the field, before they are sent to be polished, and Not now holds
   * until polish is agreed to here or the words or the name change.
   */
  const username = useAuth((s) => s.username);
  const provider = useProviderNames().polish;
  const held = useConsent(username, 'polish', provider);
  const declined = usePolishDeclined(username, provider);
  const [asked, setAsked] = useState<{ span: PolishSpan; mode: DictationMode } | null>(null);

  const wanted = offered && chosen && model.length > 0;
  const ready = wanted && held;

  const jobs = useDictationJobs;
  const job = useDictationJobs(jobOf(key));

  const planFor = useCallback(
    (): PolishPlan => ({
      model,
      strength,
      context: context?.() ?? [],
    }),
    [model, strength, context],
  );
  const plan = useCallback((): PolishPlan | null => (ready ? planFor() : null), [ready, planFor]);

  const start = useCallback(
    (span: PolishSpan, mode: DictationMode) => {
      if (!canPolish(span.dictated)) return;
      if (ready) jobs.getState().polish(key, span, planFor(), mode);
      else if (wanted && !declined) setAsked({ span, mode });
    },
    [ready, wanted, declined, planFor, jobs, key],
  );

  const drop = useCallback(() => jobs.getState().drop(key), [jobs, key]);

  const undo = () => {
    if (!job?.note) return;
    const drafts = useDrafts.getState();
    const back = undoPolished(drafts.drafts[key]?.text ?? '', job.note.span, job.note.text);
    if (back !== null) drafts.setText(key, back);
    drop();
  };

  // The one line about a failed polish says what happened and then goes away;
  // the words it is about are in the field, where they always were.
  useEffect(() => {
    if (!job?.failed) return;
    const timer = window.setTimeout(drop, POLISH_FAILED_MS);
    return () => window.clearTimeout(timer);
  }, [job, drop]);

  return {
    plan,
    start,
    undo,
    drop,
    ask: {
      open: asked !== null,
      close: () => setAsked(null),
      onAgreed: () => {
        if (asked) jobs.getState().polish(key, asked.span, planFor(), asked.mode);
      },
      onDeclined: () => {
        if (username) declinePolish(username, provider);
      },
    },
  };
}
