import { Mic, MicOff, PhoneOff, X } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, type KeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import { Button } from '../../components/Button';
import { useFocusReturn } from '../../lib/useFocusReturn';
import type { LiveStatus } from './api';
import { DraftCard } from './DraftCard';
import { HistoryPanel } from './HistoryPanel';
import { LiveConsent } from './LiveConsent';
import { liveStrings as t } from './strings';
import { Note } from './Note';
import { TranscriptList } from './TranscriptList';
import type { LiveCall } from './useLiveCall';
import { useStartTalking } from './useStartTalking';
import { statusText } from './words';
import '../../components/popover.css';
import './live.css';

/** The space between what the panel hangs under and the panel. */
const GAP_PX = 8;

interface Props {
  call: LiveCall;
  /** What the gateway says of the assistant for this account: with no call on, a "not now" takes Start's place. */
  status: LiveStatus;
  /** Ask the gateway again, answering with what it says now. */
  refresh: () => Promise<LiveStatus>;
  /** What the panel hangs under, whichever page the entry is on: the bar or the capsule it is in. */
  under: () => Element | null;
  /** Whether focus goes into the panel as it opens. */
  takesFocus: boolean;
  /** Puts focus on the entry's button: the panel is going with focus still in it. */
  giveFocusBack: () => void;
  onClose: () => void;
}

export function LivePanel({ call, status, refresh, under, takesFocus, giveFocusBack, onClose }: Props) {
  const { phase, speaker, secondsLeft, transcript, notice, muted } = call.view;
  const inCall = phase === 'live' || phase === 'ending' || phase === 'connecting';
  const panel = useRef<HTMLElement>(null);
  // A65: nothing goes to the AI speech service before the person agrees to the one named now.
  const startTalking = useStartTalking(refresh, () => void call.start());

  // A portal on the body, so no bar's own clipping or filter moves it: it is placed against the
  // viewport.
  useLayoutEffect(() => {
    const place = (): void => {
      const el = panel.current;
      const at = under();
      if (!el || !at) return;
      const top = Math.round(at.getBoundingClientRect().bottom + GAP_PX);
      el.style.setProperty('--live-top', `${top}px`);
    };
    place();
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [under]);

  useEffect(() => {
    if (takesFocus) panel.current?.focus({ preventScroll: true });
  }, [takesFocus]);
  useFocusReturn(panel, giveFocusBack);

  // Escape is the panel's only while focus is in it: the page goes on beside it. A permission it
  // asks for is a dialog of its own, and so is Escape there.
  const onKeyDown = (e: KeyboardEvent<HTMLElement>): void => {
    if (e.key !== 'Escape' || !e.currentTarget.contains(e.target as Node)) return;
    e.stopPropagation();
    onClose();
  };

  return createPortal(
    <section
      className="popover-panel live-panel"
      role="dialog"
      aria-label={t.title}
      tabIndex={-1}
      ref={panel}
      onKeyDown={onKeyDown}
    >
      <header className="live-head">
        <div>
          <h2 className="live-title">{t.title}</h2>
          <span className="live-tag">{t.experimental}</span>
        </div>
        <button type="button" className="live-close" aria-label={t.close} onClick={onClose}>
          <X size={16} />
        </button>
      </header>

      {inCall ? (
        <div className="live-status" data-speaker={speaker} data-muted={muted} aria-live="polite">
          <span className="live-orb" aria-hidden />
          <span>{statusText(call.view)}</span>
          {secondsLeft !== null && phase === 'live' ? (
            <span className="live-left">{t.timeLeft(Math.ceil(secondsLeft / 60))}</span>
          ) : null}
        </div>
      ) : (
        <Note view={call.view} status={status} onFollow={onClose} />
      )}

      {notice && inCall ? (
        <p className="live-notice" role="status">
          {t.notice}
        </p>
      ) : null}

      {inCall ? <TranscriptList entries={transcript} follow /> : null}

      <DraftCard call={call} />

      {inCall || status.available ? (
        <footer className="live-actions">
          {inCall ? (
            <>
              <Button onClick={() => call.setMuted(!muted)} disabled={phase !== 'live'}>
                {muted ? <MicOff size={16} /> : <Mic size={16} />}
                {muted ? t.unmute : t.mute}
              </Button>
              <Button
                variant="danger"
                className="live-hangup"
                onClick={call.hangUp}
                busy={phase === 'ending'}
              >
                <PhoneOff size={16} />
                {t.hangUp}
              </Button>
            </>
          ) : (
            <Button
              variant="primary"
              block
              busy={startTalking.checking}
              onClick={() => void startTalking.begin()}
            >
              <Mic size={16} />
              {t.start}
            </Button>
          )}
        </footer>
      ) : null}

      {inCall || (!status.available && call.records.length === 0) ? null : (
        <HistoryPanel records={call.records} />
      )}

      <LiveConsent
        provider={startTalking.asking}
        onClose={startTalking.stopAsking}
        onAgreed={() => void call.start()}
      />
    </section>,
    document.body,
  );
}
