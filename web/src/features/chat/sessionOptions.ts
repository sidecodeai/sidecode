import type { Session } from '../../protocol/types';

/** What `session.set` can carry from the composer. A21 adds the speed tier. */
export interface SessionOptions {
  model?: string;
  permission_mode?: string;
  effort?: string;
  speed?: string | null;
}

/**
 * The session as it will be once the device accepts the patch. Absent and null
 * are different: `speed: null` is the standard tier, which is a change, while
 * leaving `speed` out is not.
 */
export function applyOptions(session: Session, patch: SessionOptions): Session {
  const next = { ...session };
  if (patch.model !== undefined) next.model = patch.model;
  if (patch.permission_mode !== undefined) next.permission_mode = patch.permission_mode;
  if (patch.effort !== undefined) next.effort = patch.effort;
  if (patch.speed !== undefined) next.speed = patch.speed;
  return next;
}

const OPTIONS = ['model', 'permission_mode', 'effort', 'speed'] as const;

function copyOption<K extends (typeof OPTIONS)[number]>(to: Session, from: Session, option: K): void {
  to[option] = from[option];
}

/**
 * The session as it stands now, less a patch the device refused. Only what the
 * patch wrote goes back to what it was, and only where it is still there: the
 * summary has moved on meanwhile, its line alone every two seconds while a turn
 * runs (A73), and an option may have been set again, here or at the terminal.
 */
export function revertOptions(session: Session, patch: SessionOptions, previous: Session): Session {
  const next = { ...session };
  for (const option of OPTIONS) {
    if (patch[option] !== undefined && session[option] === patch[option]) copyOption(next, previous, option);
  }
  return next;
}
