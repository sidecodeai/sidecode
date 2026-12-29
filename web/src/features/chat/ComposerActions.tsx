/**
 * The end of the composer's row: the microphone, the menu of what else can be done
 * while a turn is under way, and the round button. Each keeps its place in the page
 * whatever it is doing, because an element that is moved loses the focus; it is
 * `composer.css` alone that draws Cancel beside the round button.
 */
import type { ComponentProps, KeyboardEvent } from 'react';
import { ArrowUp, Check } from 'lucide-react';
import { RoundButton, StopMark } from '../../components/RoundButton';
import { strings } from '../../strings';
import type { RoundFace } from './composerState';
import { MicButton } from './MicButton';
import { SendMenu, type StoppableTurn } from './SendMenu';
import type { ComposerVoice } from './useComposerVoice';
import { usePressGuard } from './usePressGuard';

interface Props {
  voice: ComposerVoice;
  /** The gateway transcribes, so there is a microphone to press. */
  canDictate: boolean;
  disabled: boolean;
  /** What the round button does while neither a dictation nor a wait has it. */
  face: RoundFace;
  /** What is on its way into the field or out of it, which the button waits for; else null. */
  waitingFor: string | null;
  onSubmit: () => void;
  /** Null while there is no turn, or none the device can end. */
  turn: StoppableTurn | null;
}

export function ComposerActions(props: Props) {
  const { voice, face, waitingFor, turn } = props;
  const isStop = !voice.busy && waitingFor === null && face.action === 'stop';
  return (
    <>
      {props.canDictate ? <MicButton voice={voice} disabled={props.disabled} /> : null}
      {turn && !isStop ? <SendMenu {...turn} /> : null}
      <TheRoundButton {...props} isStop={isStop} />
    </>
  );
}

function submitLabel(action: RoundFace['action']): string {
  if (action === 'start') return strings.start.begin;
  return action === 'answer' ? strings.compose.sendAnswer : strings.compose.send;
}

/** A browser presses the button in focus again for as long as Enter is held, and by then it is another. */
const pressOnce = (e: KeyboardEvent<HTMLButtonElement>) => {
  if (e.key === 'Enter' && e.repeat) e.preventDefault();
};

/** The round button, whatever it is at the moment. */
const Round = (props: ComponentProps<typeof RoundButton>) => (
  <RoundButton {...props} onKeyDown={pressOnce} />
);

/**
 * One button through everything it does, so the focus stays on it from Send to Stop
 * and from Done to Send. While it waits it is busy, not gone: nothing beside it
 * moves, and a press does nothing.
 */
function TheRoundButton({
  voice,
  face,
  waitingFor,
  onSubmit,
  turn,
  isStop,
}: Props & { isStop: boolean }) {
  const stopTakesPress = usePressGuard(isStop);

  if (voice.busy) {
    const { state } = voice.controller;
    const finishing = state === 'finishing';
    return (
      <Round
        tone="ink"
        busy={finishing}
        label={finishing ? strings.voice.finishing : strings.voice.done}
        disabled={state === 'starting'}
        onClick={voice.done}
      >
        <Check aria-hidden />
      </Round>
    );
  }
  if (waitingFor !== null) return <Round tone="ink" busy label={waitingFor} />;
  if (isStop) {
    const stopping = turn?.stopping === true;
    return (
      <Round
        tone={face.tone}
        busy={stopping}
        label={stopping ? strings.compose.stopping : strings.compose.stop}
        onClick={() => {
          if (stopTakesPress()) turn?.onStop();
        }}
      >
        <StopMark />
      </Round>
    );
  }
  return (
    <Round
      tone={face.tone}
      label={submitLabel(face.action)}
      disabled={face.disabled}
      onClick={onSubmit}
    >
      <ArrowUp aria-hidden />
    </Round>
  );
}
