import { useEffect, useImperativeHandle, useRef, type Ref, type RefObject } from 'react';
import { ComposerBox } from '../../../components/ComposerBox';
import { cx } from '../../../lib/cx';
import { useConnection } from '../../../stores/connection';
import { takesAnyFile, useDevices } from '../../../stores/devices';
import { draftOf, useDrafts } from '../../../stores/drafts';
import { NEW_SESSION, useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import { AttachButton } from '../../chat/AttachButton';
import { isRead } from '../../chat/attachments';
import { ComposerActions } from '../../chat/ComposerActions';
import { ComposerField } from '../../chat/ComposerField';
import { ComposerFiles } from '../../chat/ComposerFiles';
import { ComposerNote } from '../../chat/ComposerNote';
import { ComposerNotices } from '../../chat/ComposerNotices';
import { DictationDialogs } from '../../chat/DictationDialogs';
import { useFieldFit } from '../../chat/fieldFit';
import { OptionPickers } from '../../chat/OptionPickers';
import { useAttach } from '../../chat/useAttach';
import { useComposerErrors } from '../../chat/useComposerErrors';
import { useComposerVoice } from '../../chat/useComposerVoice';
import { useImeGuard } from '../../chat/useImeGuard';
import { useSendGuard } from '../../chat/usePressGuard';
import { VoiceMeter } from '../../voice/VoiceMeter';
import type { StartAgent } from './startAgent';
import '../../chat/composer.css';

/** What the rest of the page may ask of its box. */
export interface StartBoxHandle {
  /** Starts with what the box holds, unless words of a dictation are still to come. */
  submit: () => void;
}

interface Props {
  ref: Ref<StartBoxHandle>;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  agent: StartAgent | null;
  /** The start is out: everything on the page holds still until the answer comes. */
  busy: boolean;
  /** There is a computer, an agent and a folder to start with. */
  ready: boolean;
  /** Why nothing can start at the moment, where the page itself does not show it. */
  notice: string | null;
  onStart: () => void;
}

/**
 * The page's composer: the first message, typed or dictated, its files and what
 * the agent runs with. Both the words and the files may be left out, so the
 * button can be pressed over an empty field.
 */
export function StartBox({ ref, fieldRef, agent, busy, ready, notice, onStart }: Props) {
  const { text, attachments, refused } = useDrafts(draftOf(NEW_SESSION));
  const { errors, say, add } = useComposerErrors(NEW_SESSION, refused);
  const deviceId = useStart((s) => s.choices.deviceId) ?? undefined;
  const attach = useAttach(NEW_SESSION, useDevices(takesAnyFile(deviceId)), add);
  const ime = useImeGuard();
  const { hold: holdSend, takesPress } = useSendGuard();
  const box = useRef<HTMLDivElement>(null);
  const followTail = useRef(false);

  const stt = useConnection((s) => s.stt);
  const polish = useConnection((s) => s.polish);
  const voice = useComposerVoice({
    draftKey: NEW_SESSION,
    enabled: stt.enabled && !busy,
    streaming: stt.streaming,
    polishEnabled: polish.enabled,
    // This draft goes with the start: words that came later would leave with the
    // first message unread, or turn up on the next page that is opened.
    waitsForEveryWord: true,
    whenComposed: ime.whenComposed,
    onWords: () => {
      followTail.current = true;
    },
    holdSend,
  });
  const { takeFieldBack, dropPolish, forget, soundAlone } = voice;
  // A29: "Polished · Undo" is about words that are on their way out now.
  useEffect(() => {
    if (busy) forget();
  }, [busy, forget]);

  const placeholder = soundAlone ? '' : strings.start.placeholder;
  const expanded = useFieldFit({
    boxRef: box,
    fieldRef,
    text,
    placeholder,
    followTailRef: followTail,
  });
  useFocusOnOpen(fieldRef);

  /**
   * As in a conversation, nothing starts while the words are being said or awaited, or have only just
   * come, nor while a file is still being read.
   */
  const wordsToCome = voice.slot !== 'send';
  const filesToCome = !attachments.every(isRead);
  const submit = (): void => {
    if (!wordsToCome && !filesToCome && takesPress()) onStart();
  };
  useImperativeHandle(ref, () => ({ submit }));
  /** What the button waits for. */
  const waitingFor = busy
    ? strings.start.beginning
    : wordsToCome
      ? voice.waitingFor
      : filesToCome
        ? strings.compose.readingFiles
        : null;

  const takeFiles = (files: File[]): void => {
    say([]);
    attach(files);
  };

  const onEdit = (next: string): void => {
    takeFieldBack();
    dropPolish();
    say([]);
    useDrafts.getState().setText(NEW_SESSION, next);
  };

  return (
    <>
      <ComposerBox
        boxRef={box}
        className={cx('composer', voice.busy && 'dictating', soundAlone && 'sound-alone')}
        expanded={expanded && !soundAlone}
        above={
          <>
            <ComposerNotices
              errors={errors}
              onDismissErrors={() => say([])}
              voice={voice}
              hint={null}
            />
            {notice === null ? null : <ComposerNote role="status">{notice}</ComposerNote>}
            <ComposerFiles
              files={attachments}
              onRemove={(index) => {
                if (!busy) useDrafts.getState().removeAttachment(NEW_SESSION, index);
              }}
            />
          </>
        }
        leading={<AttachButton disabled={busy || voice.busy} onFiles={takeFiles} />}
        field={
          <ComposerField
            ref={fieldRef}
            label={strings.start.placeholder}
            text={text}
            placeholder={placeholder}
            // Not disabled: that would drop the caret of whoever pressed Enter in it.
            readOnly={busy}
            ime={ime}
            onReach={voice.reachForField}
            onEdit={onEdit}
            onFiles={busy ? null : takeFiles}
            onSubmit={submit}
          />
        }
        options={
          voice.busy ? (
            <VoiceMeter voice={voice.controller} />
          ) : agent === null ? null : (
            <OptionPickers
              agentId={agent.agent.agent}
              agent={agent.agent}
              value={agent.options}
              // Every panel of the page opens downwards, clear of the agents and the sentence.
              side="bottom"
              canSet={() => true}
              onSet={(patch) => {
                if (!busy) useStart.getState().setOptions(agent.agent.agent, patch);
              }}
            />
          )
        }
        trailing={
          <ComposerActions
            voice={voice}
            canDictate={stt.enabled}
            disabled={busy}
            face={{ action: 'start', tone: 'ink', disabled: !ready }}
            waitingFor={waitingFor}
            onSubmit={submit}
            turn={null}
          />
        }
      />
      <DictationDialogs asks={voice.asks} />
    </>
  );
}

/**
 * The page is opened to write in, so with a keyboard at hand the caret is there
 * already. On a phone it would bring up the keys over the page.
 */
function useFocusOnOpen(field: RefObject<HTMLTextAreaElement | null>): void {
  useEffect(() => {
    if (window.matchMedia?.('(pointer: coarse)').matches) return;
    const active = document.activeElement;
    if (active === null || active === document.body) field.current?.focus({ preventScroll: true });
  }, [field]);
}
