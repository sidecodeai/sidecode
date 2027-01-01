/**
 * Amendment A10/A11 helpers: how a session shared with a live terminal behaves.
 *
 * `shared` means a CLI process owns the session and the device is attached to
 * it, so the composer, approvals and the queue work exactly as for `remote`.
 * What else the attachment carries is per agent: the device reports
 * `shared_interrupt`, `shared_settings` and `shared_attachments`, each
 * defaulting to false. The Codex app-server daemon and pi's extension carry
 * all three, and so does Grok Build's leader (A28, A49); the Claude channel
 * carries the interrupt (A42), the attachments (A49), and the settings only
 * as far as the device can type them into the pseudo-terminal it owns —
 * `shared_settings_keys` says which (A40). Grok and the Claude channel take no
 * images in a prompt, so the device writes each file to disk and the prompt
 * names it (A49). A device that can hand a message to a running Claude turn
 * reports `shared_steer` as well (A51).
 */
import { agentLabel, strings } from '../../strings';
import type { AgentInfo, AttachMode, Session, SharedSettingKey } from '../../protocol/types';

/** True when the device is attached to a terminal-owned session. */
export const isShared = (session: Session): boolean => session.control === 'shared';

/**
 * A40: whether the device drives the session by typing into its terminal, which is an attached Claude Code's
 * alone. Any other attachment takes a call, and that has landed or it has not.
 */
export const isTyped = (session: Session, agent: AgentInfo | null): boolean =>
  isShared(session) && agent?.attach === 'channel';

/**
 * A10 §4.4: Stop needs the `interrupt` capability *and* a device that reports
 * `shared_interrupt`. The Codex daemon calls it; an attached Claude terminal
 * is typed an Escape (A42), and a device with no shim reports neither.
 */
export function canInterruptShared(agent: AgentInfo | null): boolean {
  return agent?.shared_interrupt === true && agent.capabilities.includes('interrupt');
}

/**
 * A11/A40 §4.2: one setting's picker on a shared session. The device must
 * forward `session.set` to the CLI at all, and the setting must be one it
 * forwards: `shared_settings_keys` names the subset, and its absence means all
 * four. Claude's pseudo-terminal takes a typed `/model` and `/effort` but has
 * nothing to type for the permission mode, so that one stays the terminal's.
 */
export function canSetShared(agent: AgentInfo | null, key: SharedSettingKey): boolean {
  if (agent?.shared_settings !== true) return false;
  const keys = agent.shared_settings_keys;
  return keys === undefined || keys.includes(key);
}

/**
 * A11 §4.2: whether attachments reach the CLI through the attachment. When
 * they cannot, the attachment button is not rendered at all.
 */
export function canAttachShared(agent: AgentInfo | null): boolean {
  return agent?.shared_attachments === true;
}

/**
 * §5, A51 and A84: whether `auto` on a running session steers its turn rather
 * than queueing behind it. An agent that lists `steer` does so wherever it
 * runs; a shared session does as well when the device reports `shared_steer`,
 * because the device hands the message to the turn at its next batch of tool
 * calls, or starts the next turn with it when none is left.
 */
export function canSteer(agent: AgentInfo | null, session: Session): boolean {
  if (!agent) return false;
  return agent.capabilities.includes('steer') || (isShared(session) && agent.shared_steer === true);
}

/** What sets a device up to join an agent's terminal sessions (`docs/CLIENT.md`). */
const SET_UP: Record<AttachMode, string> = {
  channel: 'rc-client shim install',
  daemon: 'rc-client codex setup',
  extension: 'rc-client pi setup',
  leader: 'rc-client grok setup',
};

/**
 * Over the field of a `terminal` session: how to have one that takes messages
 * from the terminal and from here. The agent is started again, once the device
 * is set up where it is not yet (`attach_ready`), and as its attachment needs
 * it: a shell finds the shim only if it was opened after the shim came, and
 * Codex given an option, or Grok Build in a sandbox, runs apart from what the
 * device joins. Null where the agent has no attachment, the device does not say
 * whether it is ready, or has a command to run and no name yet to say it by.
 */
export function attachHint(agent: AgentInfo | null, device: string | undefined): string | null {
  if (!agent?.attach || agent.attach_ready === undefined) return null;
  const s = strings.compose;
  const name = agentLabel(agent.agent);
  const how = s.startHow[agent.attach];
  const hint = agent.attach_ready
    ? s.startAgain(name, how)
    : device && s.setUpAndStart(SET_UP[agent.attach], device, name, how);
  if (!hint) return null;
  return needsAdmin(agent) ? s.adminFirst(hint) : hint;
}

/**
 * On these plans Claude Code hears nothing the shim passes on until an admin has
 * allowed channels, and the device cannot tell whether one has.
 */
const needsAdmin = ({ attach, accounts = [] }: AgentInfo): boolean =>
  attach === 'channel' &&
  accounts.some(({ method, plan }) => method === 'account' && (plan === 'team' || plan === 'enterprise'));

/**
 * The chip on a user bubble that says where the message got to. A19 leaves one
 * case: a message the CLI read as mid-turn data, which the device will send
 * again. A message the device is still holding is a queue entry, not a bubble.
 */
export function deliveryLabel(delivery: string | undefined): string | null {
  if (delivery === 'absorbed') return strings.chat.deliveryAbsorbed;
  return null;
}
