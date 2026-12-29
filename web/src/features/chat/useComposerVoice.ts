/**
 * Dictation into a composer's field (`docs/DESIGN.md` § "The composer", A57).
 * It works on a draft by its key and knows no session, so a conversation and a
 * session that does not exist yet dictate the same way. It draws nothing: the
 * composer reads what to show from here, and `DictationDialogs` draws what has
 * to be asked first.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { strings } from '../../strings';
import type { PolishContextItem } from '../../protocol/types';
import { useConsent } from '../../stores/aiConsent';
import { useAuth } from '../../stores/auth';
import {
  jobOf,
  jobsEpoch,
  useDictationJobs,
  type DictationNotice,
  type JobPhase,
  type LandingGate,
} from '../../stores/dictationJobs';
import { landsAside, useDrafts } from '../../stores/drafts';
import { useProviderNames } from '../consent/providerNames';
import { useLive } from '../live/store';
import { dictationMode, type DictationMode } from '../voice/dictationMode';
import { mergeDraft } from '../voice/draft';
import { primarySlot, type PolishPhase, type PrimarySlot } from '../voice/primarySlot';
import { useVoice, type VoiceController } from '../voice/useVoice';
import { useDraftPolish, type PolishAsk } from './useDraftPolish';

interface Options {
  /** The draft the words go into. */
  draftKey: string;
  /** The gateway transcribes, and the field can take its words. A dictation ends with this. */
  enabled: boolean;
  /**
   * Whether a new dictation may begin. One under way goes on regardless: its words
   * come from the gateway and go into the draft, so a computer that goes offline
   * cuts nobody off.
   */
  mayBegin?: boolean;
  /**
   * A57: whether the gateway's speech backend returns words while the audio is
   * still arriving. False makes every dictation a batch one; absent — a gateway
   * too old to say — keeps the live words.
   */
  streaming: boolean | undefined;
  /** A29: this gateway has a polish model, so the setting can take effect. */
  polishEnabled: boolean;
  /** A29: the conversation the polish model is given, read when a dictation ends. */
  polishContext?: (() => PolishContextItem[]) | undefined;
  /**
   * A57: words typed while a batch dictation's are on their way give the button
   * back in a conversation, whose next draft takes those that come later. Set
   * where there is no next draft: then the button waits for every one of them.
   */
  waitsForEveryWord?: boolean;
  /** The field's gate: a landing waits there while an input method composes. */
  whenComposed: LandingGate;
  /** Dictated words went into the field, whose end is now the newest of them. */
  onWords: () => void;
  /**
   * The words the person is left with have just come, the model's included, or Done has just become
   * Send under their finger. Nothing they press at once is about that (`useSendGuard`).
   */
  holdSend: () => void;
}

/** What has to be asked before a dictation, or before its polish. */
export interface DictationAsks {
  /** A65: the permission the first recording waits for. */
  dictation: { open: boolean; close: () => void; onAgreed: () => void };
  polish: PolishAsk;
}

export interface ComposerVoice {
  /** The run on screen, for its waveform and its clock. */
  controller: VoiceController;
  /** Dictation has the field: connecting, listening, or awaiting its last word. */
  busy: boolean;
  /**
   * The words of a dictation are still to be written into the draft, or to be exchanged for the
   * model's. That goes on where Send is the person's again (`awaitingWords`).
   */
  writing: boolean;
  /**
   * A57: a batch dictation writes nothing before its end, so until there are words
   * its waveform has the field's room too, on one row on a phone as well.
   */
  soundAlone: boolean;
  /** What the composer's primary slot holds, as far as dictation and polish go. */
  slot: PrimarySlot;
  /** What is being waited for while the slot is `working`. */
  waitingFor: string;
  /** The one quiet line over the field while words are being said or awaited. */
  status: string | null;
  /** What went wrong with a dictation, until it is dismissed. */
  notice: DictationNotice | null;
  dismissNotice: () => void;
  /** A29: the model's words are in the field, and Undo puts the spoken ones back. */
  polished: boolean;
  undoPolish: () => void;
  /** The model could not polish; the words are in the field as they were spoken. */
  polishFailed: boolean;
  /** A66: the microphone was pressed while the voice assistant's call holds it. */
  micHeld: boolean;
  closeMicHeld: () => void;
  /** A dictation may begin. One per draft: a new one waits for the words of the last to land. */
  canStart: boolean;
  /** Cancel has something to end: a dictation in the field, or the button's wait for its words. */
  canCancel: boolean;
  /** The microphone was pressed. */
  start: () => void;
  done: () => void;
  cancel: () => void;
  /** The field is the person's again, by a keystroke or because it takes something else. */
  takeFieldBack: () => void;
  /** The same by a pointer on the field, which may have been on its way to Done. */
  reachForField: () => void;
  /** An edit is the person taking the words back: the polish and its note go. */
  dropPolish: () => void;
  /**
   * A send, an answer or a new dictation is done with the job, its notice
   * included, which an edit alone leaves standing.
   */
  forget: () => void;
  asks: DictationAsks;
}

/** One dictation, as the field it writes into sees it. */
interface Dictation {
  /** The draft it started from. */
  base: string;
  /**
   * What it last wrote, which tells a keystroke that landed in between from its
   * own words. A batch run writes nothing before its end, so it stays `base`.
   */
  applied: string;
  mode: DictationMode;
  /** A57: the queued message the field was editing when it started, if any. */
  editTs: number | null;
}

/** What the draft holds this tick. A transcript arrives between renders. */
const textOf = (key: string): string => useDrafts.getState().drafts[key]?.text ?? '';

export function useComposerVoice({
  draftKey: key,
  enabled,
  mayBegin = true,
  streaming,
  polishEnabled,
  polishContext,
  waitsForEveryWord = false,
  whenComposed,
  onWords,
  holdSend,
}: Options): ComposerVoice {
  const dictation = useRef<Dictation | null>(null);
  const jobs = useDictationJobs;
  const job = useDictationJobs(jobOf(key));
  const wordless = useDrafts((s) => (s.drafts[key]?.text ?? '') === '');
  const polish = useDraftPolish({ draftKey: key, offered: polishEnabled, context: polishContext });

  // A65: nothing is recorded until this browser holds the account's permission
  // for the speech provider the gateway names now. The microphone asks for it.
  const username = useAuth((s) => s.username);
  const held = useConsent(username, 'dictation', useProviderNames().dictation);
  const [asking, setAsking] = useState(false);
  // A66: a press of the microphone while the voice assistant's call holds it says so instead.
  const callHoldsMic = useLive((s) => s.view.phase === 'connecting' || s.view.phase === 'live');
  const [micHeld, setMicHeld] = useState(false);

  const forget = useCallback(() => jobs.getState().forget(key), [jobs, key]);

  // This composer is the draft's open one while it is mounted: a result that
  // lands now is seen, and one that landed before is seen from here on. Its
  // field holds a landing back while an input method composes.
  useEffect(() => {
    jobs.getState().open(key, whenComposed);
    return () => jobs.getState().leave(key);
  }, [jobs, key, whenComposed]);

  /**
   * Dictation writes into this field and nothing else: no utterance is sent by
   * the act of stopping the recording, and a failure keeps the words it did
   * recognise rather than dropping them.
   */
  const controller = useVoice({
    enabled,
    // Leaving mid-dictation hands the rest of it to the job store, which
    // finishes the transcript and the polish into this draft; so does reaching
    // for the field of a batch dictation (A57).
    onDetach: () => {
      const run = dictation.current;
      if (!run) return null;
      dictation.current = null;
      return jobs.getState().handoff(key, { ...run, plan: polish.plan() });
    },
    onTranscript: (transcript, isFinal) => {
      const run = dictation.current;
      if (!run) return;
      if (isFinal) holdSend();
      if (run.mode === 'batch') {
        if (isFinal) landBatch(transcript, run.editTs);
        return;
      }
      if (textOf(key) !== run.applied) return;
      const next = mergeDraft(run.base, transcript);
      // Every transcript that changes the field leaves the end of the words in
      // view — while listening, and through the finishing spinner. A transcript
      // that writes nothing new redraws nothing, so it asks for nothing.
      if (next !== run.applied) onWords();
      run.applied = next;
      if (isFinal) dictation.current = null;
      useDrafts.getState().setText(key, next);
      // A29: polishing starts on the last transcript of a dictation, once the
      // words are in the field and the field is the person's again.
      if (isFinal) polish.start({ base: run.base, dictated: transcript }, run.mode);
    },
  });

  /**
   * A57: a batch dictation's words arrive once, whole, after Done, and join
   * whatever the field holds by then: words that got there first stay first
   * and the transcript is appended, never written over them, as it is for a
   * job that lands in the background. Polish then runs as for any dictation.
   * They wait for an input method's composition to end, and belong to the
   * draft the mic was pressed on, set aside while a queued message is edited,
   * where they wait unpolished.
   */
  function landBatch(transcript: string, editTs: number | null) {
    dictation.current = null;
    const born = jobsEpoch();
    whenComposed(() => {
      // Words held for a composition through a sign-out belong to nobody.
      if (born !== jobsEpoch()) return;
      const draft = useDrafts.getState().drafts[key];
      if (landsAside(draft, editTs)) {
        const aside = draft?.editing?.aside.text ?? '';
        useDrafts.getState().setAside(key, mergeDraft(aside, transcript));
        return;
      }
      const before = textOf(key);
      const next = mergeDraft(before, transcript);
      if (next !== before) {
        holdSend();
        onWords();
        useDrafts.getState().setText(key, next);
      }
      polish.start({ base: before, dictated: transcript }, 'batch');
    });
  }

  const { state } = controller;
  const busy = state === 'starting' || state === 'listening' || state === 'finishing';
  const jobPhase = job?.phase;
  // Every step of a job after the wait for its words is one that wrote into the field, or that ended
  // the button's wait.
  useLayoutEffect(() => {
    if (jobPhase !== undefined && jobPhase !== 'finishing') holdSend();
  }, [jobPhase, holdSend]);
  // A57: a batch transcript the person has typed over is still on its way, but
  // Send's slot is theirs again; it is appended when it comes.
  const awaitingWords =
    jobPhase === 'finishing' && (waitsForEveryWord || job?.typedOver !== true);
  const polishPhase: PolishPhase =
    jobPhase === 'polishing' || awaitingWords
      ? 'polishing'
      : job?.note
        ? 'polished'
        : job?.failed
          ? 'failed'
          : 'idle';
  /**
   * What went wrong with a dictation, in one place: the run on screen says it
   * through the controller, and a batch run handed to the job store through
   * its job, whichever composer opens the draft. The job's stays through edits,
   * and dismissing it forgets the job.
   */
  const notice: DictationNotice | null =
    state === 'error' && controller.error
      ? { message: controller.error }
      : jobPhase === 'interrupted'
        ? (job?.notice ?? null)
        : null;

  /** The dictation the microphone was pressed for, the permission held. */
  const begin = () => {
    // Agreed to too late, as when the computer has gone offline meanwhile.
    if (!enabled || !mayBegin) return;
    setMicHeld(false);
    forget();
    const mode = dictationMode(streaming);
    const draft = useDrafts.getState().drafts[key];
    const text = draft?.text ?? '';
    dictation.current = { base: text, applied: text, mode, editTs: draft?.editing?.ts ?? null };
    controller.start(mode);
  };

  const start = () => {
    if (callHoldsMic) setMicHeld(true);
    else if (held) begin();
    else setAsking(true);
  };

  /**
   * Cancel leaves nothing of the dictation. A live run's words are in the field
   * already, so they are taken out again, unless something else has written
   * there since. Words still on their way to it are waited for no longer.
   */
  const cancel = () => {
    const run = dictation.current;
    dictation.current = null;
    controller.cancel();
    jobs.getState().abandon(key);
    if (run && textOf(key) === run.applied) useDrafts.getState().setText(key, run.base);
  };

  /**
   * Reaching for the field takes it back: dictation stops and the words it did
   * recognise stay. A keystroke is one way to reach for it; a pointer down on
   * the field is the other, which is how a person reads back what was just
   * said — the field stops following the words the moment it is touched. The
   * field's own programmatic focus, taking a command row for instance, is not
   * a pointer and ends nothing. A57: a batch dictation has put nothing in the
   * field yet, so reaching for it hands it to the job store instead, as
   * leaving the session does: its words land after whatever is typed.
   */
  const takeFieldBack = () => {
    if (!busy) return;
    controller.takeover();
    dictation.current = null;
  };
  const reachForField = () => {
    if (busy) holdSend();
    takeFieldBack();
  };

  return {
    controller,
    busy,
    writing: busy || jobPhase === 'finishing' || jobPhase === 'polishing' || polish.ask.open,
    soundAlone: busy && controller.mode === 'batch' && wordless,
    slot: primarySlot(state, polishPhase),
    waitingFor: jobPhase === 'finishing' ? strings.voice.finishing : strings.voice.polishing,
    status: statusLine(controller, jobPhase),
    notice,
    dismissNotice: state === 'error' ? controller.dismissError : forget,
    polished: polishPhase === 'polished',
    undoPolish: polish.undo,
    polishFailed: polishPhase === 'failed',
    micHeld,
    closeMicHeld: () => setMicHeld(false),
    canStart: mayBegin && jobPhase !== 'finishing',
    canCancel: busy || awaitingWords,
    start,
    done: controller.done,
    cancel,
    takeFieldBack,
    reachForField,
    dropPolish: polish.drop,
    forget,
    asks: {
      dictation: { open: asking, close: () => setAsking(false), onAgreed: begin },
      polish: polish.ask,
    },
  };
}

/** The run on screen says what it is doing; without one, the job that follows a run does. */
function statusLine(controller: VoiceController, jobPhase: JobPhase | undefined): string | null {
  switch (controller.state) {
    case 'starting':
      return strings.voice.connecting;
    case 'listening':
      return controller.mode === 'batch' ? strings.voice.recording : strings.voice.transcribing;
    case 'finishing':
      return strings.voice.finishing;
    case 'idle':
    case 'error':
      if (jobPhase === 'finishing') return strings.voice.finishing;
      return jobPhase === 'polishing' ? strings.voice.polishing : null;
  }
}
