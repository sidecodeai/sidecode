/**
 * A21 — the card the model's word opens: the speed tier and the model on one
 * row, the effort slider under it. It stays open until it is dismissed, so
 * several changes can be made in one visit, and the model list takes the card
 * over rather than stacking a second popover on top of it.
 */
import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react';
import { ChevronRight, Zap } from 'lucide-react';
import { cx } from '../../lib/cx';
import { agentLabel, strings } from '../../strings';
import type { Choice, SharedSettingKey } from '../../protocol/types';
import { ChoiceList } from './ChoiceList';
import { labelOf, labelPairs, type LabelPair } from './modelLabels';
import type { PickedOptions } from './OptionPickers';
import type { SessionOptions } from './sessionOptions';
import { SizedBox } from './SizedBox';
import './modelCard.css';

/** What the card is made of, of which a command opens it at one (A82). */
export type CardPart = 'model' | 'effort' | 'speed';

interface Props {
  agentId: string;
  value: PickedOptions;
  models: Choice[];
  efforts: Choice[];
  speeds: Choice[];
  /** What it was opened for, where the keys go on: the list of models, the slider or the lightning. */
  part?: CardPart | null;
  /** A40: a row the device cannot change is not drawn as a control. */
  canSet: (key: SharedSettingKey) => boolean;
  onSet: (patch: SessionOptions) => void;
}

export function ModelCard({ agentId, value, models, efforts, speeds, part = null, canSet, onSet }: Props) {
  const [picking, setPicking] = useState(part === 'model');
  // The stop the thumb is on, which the word beside the model name reads: the
  // card says what was chosen the moment it is chosen, not when the device
  // echoes it back. -1 while the session's effort is none of the agent's.
  const stop = efforts.findIndex((effort) => effort.id === value.effort);
  const [index, setIndex] = useState(stop);
  const [drawnStop, setDrawnStop] = useState(stop);
  const modelText = labelOf(models, value.model) ?? agentLabel(agentId);

  // A change from anywhere else — a `/model` in the terminal, another tab —
  // wins over the position the thumb was left in.
  if (drawnStop !== stop) {
    setDrawnStop(stop);
    setIndex(stop);
  }

  if (picking) {
    return (
      <div className="model-card-list">
        <ChoiceList
          label={strings.composer.model}
          options={models}
          chosen={value.model}
          takesFocus={part === 'model'}
          onChoose={(model) => {
            setPicking(false);
            if (value.model !== model) onSet({ model });
          }}
        />
      </div>
    );
  }

  const effortText = index >= 0 ? (efforts[index]?.label ?? null) : labelOf(efforts, value.effort);
  // The row is as wide as the widest model-and-effort pair the agent offers, so
  // neither the chevron nor the card's edge moves while a level is chosen.
  const nameRow = (
    <SizedBox
      className="model-card-name-box"
      alternatives={labelPairs(models, efforts)}
      alternative={(pair) => <NameLabel pair={pair} />}
    >
      <NameLabel pair={{ model: modelText, effort: effortText }} />
    </SizedBox>
  );

  return (
    <div className="model-card">
      <div className="model-card-top">
        {speeds.length > 0 && canSet('speed') ? (
          <SpeedToggle chosen={value.speed} speeds={speeds} takesFocus={part === 'speed'} onSet={onSet} />
        ) : null}
        {models.length > 0 && canSet('model') ? (
          <button
            type="button"
            className="model-card-name"
            aria-label={strings.a11y.choice(strings.composer.model, modelText)}
            onClick={() => setPicking(true)}
          >
            {nameRow}
            <ChevronRight size={14} aria-hidden className="model-card-chevron" />
          </button>
        ) : (
          <span className="model-card-name static">{nameRow}</span>
        )}
      </div>
      {efforts.length > 0 && canSet('effort') ? (
        <EffortSlider
          chosen={value.effort}
          efforts={efforts}
          index={index}
          // After `/model` it comes on screen once a model was chosen, and the keys go on in it.
          takesFocus={part === 'effort' || part === 'model'}
          onIndex={setIndex}
          onSet={onSet}
        />
      ) : null}
    </div>
  );
}

/** Gives a control the focus as it comes on screen, where the card was opened for it. */
function useFocus(control: RefObject<HTMLElement | null>, takesFocus: boolean): void {
  useEffect(() => {
    if (takesFocus) control.current?.focus();
  }, [control, takesFocus]);
}

/**
 * The model name and, beside it, the effort word the thumb is on. Every copy is
 * drawn the same way, because the hidden ones are what give the row its width.
 */
function NameLabel({ pair }: { pair: LabelPair }) {
  return (
    <>
      <span>{pair.model}</span>
      {pair.effort === null ? null : (
        <span className="model-card-effort" data-effort-word>
          {pair.effort}
        </span>
      )}
    </>
  );
}

/**
 * One stop per effort level, in the order the agent lists them. The pill is
 * filled to the thumb and carries one dot per stop, so the number of levels can
 * be read before anything moves; nothing else is drawn — no numbers, no labels
 * under the track — because the word beside the model name is what the thumb is
 * saying. The value is only sent when the thumb is released, which is the DOM's
 * own `change` rather than React's (which fires on every step).
 *
 * The native range input stays: it is the interaction and the keyboard. It is
 * drawn transparent on top of the pill, so the arrow keys still move one stop.
 */
function EffortSlider({
  chosen,
  efforts,
  index,
  takesFocus,
  onIndex,
  onSet,
}: {
  chosen: string | null;
  efforts: Choice[];
  /** The live stop, owned by the card so the word above can read it. */
  index: number;
  takesFocus: boolean;
  onIndex: (index: number) => void;
  onSet: (patch: SessionOptions) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const value = Math.max(0, index);
  const last = Math.max(1, efforts.length - 1);
  useFocus(input, takesFocus);

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    const commit = () => {
      const picked = efforts[Number(el.value)];
      if (picked && picked.id !== chosen) onSet({ effort: picked.id });
    };
    el.addEventListener('change', commit);
    return () => el.removeEventListener('change', commit);
  }, [efforts, chosen, onSet]);

  return (
    <div
      className="effort-track"
      style={{ '--fill': `${(value / last) * 100}%` } as CSSProperties}
    >
      {/* Inset by half a thumb, which is where the thumb's centre travels. The
          lowest stop fills nothing: its cap would only show around the thumb. */}
      <span className="effort-fill-layer" aria-hidden>
        {value > 0 ? <span className="effort-fill" /> : null}
      </span>
      <span className="effort-dots" aria-hidden>
        {efforts.map((effort, stop) => (
          <span
            key={effort.id}
            className={cx('effort-dot', value > 0 && stop <= value && 'filled')}
            style={{ left: `${(stop / last) * 100}%` }}
          />
        ))}
      </span>
      <input
        ref={input}
        type="range"
        className="effort-slider"
        min={0}
        max={efforts.length - 1}
        step={1}
        value={value}
        aria-label={strings.composer.effort}
        aria-valuetext={efforts[value]?.label ?? ''}
        onChange={(e) => onIndex(Number(e.target.value))}
      />
    </div>
  );
}

/** A21: standard → each tier the agent lists → standard, one tap at a time. */
function SpeedToggle({
  chosen,
  speeds,
  takesFocus,
  onSet,
}: {
  chosen: string | null;
  speeds: Choice[];
  takesFocus: boolean;
  onSet: (patch: SessionOptions) => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useFocus(button, takesFocus);
  const tier = speeds.find((speed) => speed.id === chosen) ?? null;
  return (
    <button
      ref={button}
      type="button"
      className={cx('speed-toggle', tier && 'on')}
      aria-pressed={tier !== null}
      aria-label={strings.composer.speed(tier?.label ?? strings.composer.speedStandard)}
      onClick={() => {
        const next = speeds[speeds.findIndex((speed) => speed.id === chosen) + 1] ?? null;
        onSet({ speed: next?.id ?? null });
      }}
    >
      <Zap size={15} aria-hidden />
    </button>
  );
}
