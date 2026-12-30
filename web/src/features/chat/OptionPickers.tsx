/**
 * The permission mode and the model in a composer (`docs/DESIGN.md` § "The
 * control row"), each a quiet word that opens its list. They know what an agent
 * offers and what is chosen, never a session, so a conversation and a session
 * that does not exist yet are given the same pickers.
 */
import { useImperativeHandle, useMemo, useRef, useState, type Ref } from 'react';
import { Zap } from 'lucide-react';
import { Popover, type PopoverHandle } from '../../components/Popover';
import { cx } from '../../lib/cx';
import { agentLabel, strings } from '../../strings';
import type { AgentInfo, SharedSettingKey } from '../../protocol/types';
import { ChoiceList } from './ChoiceList';
import { ModelCard, type CardPart } from './ModelCard';
import { labelOf, namedModels, namedOptions } from './modelLabels';
import type { SessionOptions } from './sessionOptions';
import { useWordFit } from './wordFit';
import './composerWord.css';

/** What is chosen, each null while nothing is known of it; a null `speed` is the standard tier. */
export interface PickedOptions {
  model: string | null;
  effort: string | null;
  speed: string | null;
  permission_mode: string | null;
}

/** For a command that opens one of them (A82). */
export interface PickersHandle {
  /** The list opens as from its word, and the focus goes back to `opener` with it. */
  open: (picker: CardPart | 'permissions', opener: HTMLElement | null) => void;
}

interface Props {
  ref?: Ref<PickersHandle> | undefined;
  agentId: string;
  /** What the device says the agent offers, or null while it is not known. */
  agent: AgentInfo | null;
  value: PickedOptions;
  /**
   * A10/A11/A17/A40: whether this one setting is the device's to change. False
   * for every setting of a `terminal` session, and for the ones a shared
   * session's attachment does not carry. What the device cannot change it
   * shows: the word stays, says what the transcript said and opens nothing.
   */
  canSet: (key: SharedSettingKey) => boolean;
  onSet: (patch: SessionOptions) => void;
  /** Where the lists open: over the row, unless there is no room above it. */
  side?: 'top' | 'bottom';
}

export function OptionPickers({ ref, agentId, agent, value, canSet, onSet, side = 'top' }: Props) {
  const { models, modes, efforts, speeds } = useMemo(
    () => ({
      models: namedModels(agent?.models),
      modes: namedOptions(agent?.permission_modes),
      efforts: namedOptions(agent?.efforts),
      speeds: namedOptions(agent?.speeds),
    }),
    [agent],
  );

  const modeList = useRef<PopoverHandle>(null);
  const card = useRef<PopoverHandle>(null);
  /** The part of the card that was asked for last. */
  const [part, setPart] = useState<CardPart | null>(null);
  useImperativeHandle(
    ref,
    () => ({
      open: (picker, opener) => {
        if (picker !== 'permissions') setPart(picker);
        (picker === 'permissions' ? modeList : card).current?.openFrom(opener);
      },
    }),
    [],
  );

  const modeText = labelOf(modes, value.permission_mode);
  const speedText = labelOf(speeds, value.speed);
  // "Opus 4.6 · High": what runs, and how hard, in one word of the row.
  const running = [labelOf(models, value.model), labelOf(efforts, value.effort)].filter(
    (text) => text !== null,
  );
  const [runs = agentLabel(agentId), howHard] = running;
  const hasCard = models.length > 0 || efforts.length > 0 || speeds.length > 0;
  // A40: the card is the one control for three settings, so it opens as soon
  // as one of them is the device's. The rows inside it answer for themselves.
  const cardLive = canSet('model') || canSet('effort') || canSet('speed');

  return (
    <>
      {canSet('permission_mode') ? (
        modes.length > 0 ? (
          <Popover
            ref={modeList}
            side={side}
            align="start"
            chevron={false}
            popup="listbox"
            ariaLabel={strings.composer.permissionMode}
            valueText={modeText}
            className="composer-anchor composer-word-root"
            triggerClassName="composer-word"
            label={<WordLabel text={modeText ?? strings.composer.permissionMode} />}
          >
            {(close, fromElsewhere) => (
              <ChoiceList
                label={strings.composer.permissionMode}
                options={modes}
                chosen={value.permission_mode}
                takesFocus={fromElsewhere}
                onChoose={(permission_mode) => {
                  onSet({ permission_mode });
                  close();
                }}
              />
            )}
          </Popover>
        ) : null
      ) : (
        <TerminalSetting
          name={strings.composer.permissionMode}
          texts={modeText === null ? [] : [modeText]}
        />
      )}
      {cardLive ? (
        hasCard ? (
          <Popover
            ref={card}
            side={side}
            // The last word of the row: its card opens towards the middle of the bar.
            align="end"
            chevron={false}
            ariaLabel={strings.composer.modelCard}
            // In words: what it shows, then the tier its lightning stands for.
            valueText={[runs, howHard, speedText].filter(Boolean).join(' · ')}
            className="composer-anchor composer-word-root yields"
            triggerClassName="composer-word"
            label={<WordLabel text={runs} extra={howHard} fast={speedText !== null} />}
          >
            {(_, fromElsewhere) => (
              <ModelCard
                key={fromElsewhere ? part : null}
                agentId={agentId}
                value={value}
                models={models}
                efforts={efforts}
                speeds={speeds}
                part={fromElsewhere ? part : null}
                canSet={canSet}
                onSet={onSet}
              />
            )}
          </Popover>
        ) : null
      ) : (
        <TerminalSetting name={strings.composer.modelCard} texts={running} speed={speedText} yields />
      )}
    </>
  );
}

/**
 * The word itself. What follows its dot is drawn whole or not at all, so a phone
 * reads "Opus 4.6" and never "Opus 4.6 · H…". The lightning before it is the only
 * sign that a faster tier is on.
 */
function WordLabel({
  text,
  extra,
  fast = false,
}: {
  text: string;
  extra?: string | undefined;
  fast?: boolean;
}) {
  const line = useRef<HTMLSpanElement>(null);
  useWordFit(line);
  return (
    <>
      {fast ? <Zap size={12} aria-hidden className="speed-glyph" /> : null}
      <span className="composer-word-text" ref={line}>
        <span>{text}</span>
        {extra === undefined ? null : <span>{` · ${extra}`}</span>}
      </span>
    </>
  );
}

/**
 * A17: one value a terminal chose, where its picker would be. It reads like the
 * word beside it, opens nothing, and carries the whole sentence for assistive
 * technology, because on its own "auto" says nothing about who set it. A21
 * folds the model, the effort and the tier into one of them, as the card does.
 * A value the device has not seen draws nothing at all.
 */
function TerminalSetting({
  name,
  texts,
  speed = null,
  yields = false,
}: {
  name: string;
  texts: string[];
  speed?: string | null;
  yields?: boolean;
}) {
  const [text, extra] = texts;
  if (text === undefined) return null;
  const sentence = strings.composer.setInTerminal(
    name,
    [text, extra, speed].filter(Boolean).join(' · '),
  );
  return (
    <span
      className={cx('composer-word readonly', yields && 'yields')}
      role="note"
      title={sentence}
      aria-label={sentence}
    >
      <WordLabel text={text} extra={extra} fast={speed !== null} />
    </span>
  );
}
