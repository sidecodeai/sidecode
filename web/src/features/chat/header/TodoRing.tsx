import type { TodoProgress } from './todoProgress';

/** The drawing's own units, which are px at its natural size. */
const SIZE = 16;
const RADIUS = 6;
const AROUND = 2 * Math.PI * RADIUS;

/** The part of the list that is done, as an arc. It is drawn for the eye: the words beside it say the numbers. */
export function TodoRing({ done, total }: TodoProgress) {
  const circle = { cx: SIZE / 2, cy: SIZE / 2, r: RADIUS };
  return (
    <svg className="todo-ring" viewBox={`0 0 ${SIZE} ${SIZE}`} aria-hidden focusable="false">
      <circle {...circle} className="todo-ring-track" />
      {/* An arc of no length would still draw its round ends, as a dot. */}
      {done > 0 ? (
        <circle
          {...circle}
          className="todo-ring-done"
          strokeDasharray={`${AROUND * Math.min(1, done / total)} ${AROUND}`}
          transform={`rotate(-90 ${SIZE / 2} ${SIZE / 2})`}
        />
      ) : null}
    </svg>
  );
}
