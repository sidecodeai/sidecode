/**
 * What the composer shows of a dictation while it runs: the waveform and how long
 * it has been listening. The way out of it, Done and Cancel, is the composer's own
 * (`docs/DESIGN.md` § "The composer").
 *
 * After Done the waveform rests and the timer gives way to "Transcribing…" (A57),
 * in the same room, so nothing in the row moves while the last words come.
 */
import { useCallback, useRef } from 'react';
import { clock } from '../../lib/format';
import { strings } from '../../strings';
import type { VoiceController } from './useVoice';
import { Waveform } from './Waveform';
import './voice.css';

/** The timer reads m:ss, and an hour of listening reads 59:59. */
const LONGEST_MS = 3_599_000;

export function VoiceMeter({ voice }: { voice: VoiceController }) {
  const resting = voice.state === 'finishing';
  const elapsed = clock(Math.min(voice.elapsedMs, LONGEST_MS));
  const timer = useRef<HTMLSpanElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  // The label ends where the timer ends and reaches left over the waveform.
  const cover = useCallback(
    () => Math.max(0, (label.current?.offsetWidth ?? 0) - (timer.current?.offsetWidth ?? 0)),
    [],
  );

  return (
    <div className="voice-meter" data-phase={resting ? 'resting' : 'listening'}>
      <div className="voice-bars">
        <Waveform levels={voice.levels} resting={resting} cover={cover} />
      </div>
      <span className="voice-clock">
        <span
          ref={timer}
          className="mono voice-timer"
          aria-label={strings.voice.listeningFor(elapsed)}
          aria-hidden={resting || undefined}
        >
          {elapsed}
        </span>
        <span ref={label} className="voice-busy" aria-hidden={!resting || undefined}>
          {strings.voice.rowTranscribing}
        </span>
      </span>
    </div>
  );
}
