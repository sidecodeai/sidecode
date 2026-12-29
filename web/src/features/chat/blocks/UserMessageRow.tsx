import { Paperclip } from 'lucide-react';
import { cx } from '../../../lib/cx';
import { useNow } from '../../../lib/useNow';
import { strings } from '../../../strings';
import { deliveryLabel } from '../attach';
import { useOutbox, type PendingSend } from '../../../stores/outbox';
import { isUnconfirmed, type OptimisticBlock } from '../../../stores/timeline';
import { useUploads } from '../../../stores/uploads';
import type { UserMessageEvent } from '../../../protocol/types';
import { CopyWhole } from './CopyWhole';
import { UploadLine } from './UploadLine';

interface Props {
  event: UserMessageEvent;
  /** A12: set while this app is still waiting for the device to echo the send. */
  pending?: OptimisticBlock;
}

/** What the person said, on their side: where it came from above the bubble, how far it got below it. */
export function UserMessageRow({ event, pending }: Props) {
  // A10: on a shared session the device may still be holding this message.
  const delivery = deliveryLabel(event.delivery);
  const origin = originLabel(event.source);
  const attached = event.attachments?.length ?? 0;
  return (
    <div className="user-row">
      {origin ? <span className="user-origin">{origin}</span> : null}
      <div className={cx('user-bubble', pending !== undefined && 'pending')}>
        {event.text ? <p>{event.text}</p> : null}
        {attached > 0 ? (
          <p className="user-attachments">
            <Paperclip size={14} aria-hidden />
            {strings.chat.attachments(attached)}
          </p>
        ) : null}
        {event.text ? (
          <CopyWhole text={event.text} label={strings.chat.copyMessage} corner="left" />
        ) : null}
      </div>
      {pending ? <PendingChip block={pending} /> : null}
      {!pending && delivery ? <span className="delivery-chip">{delivery}</span> : null}
    </div>
  );
}

/**
 * The caption above the bubble. A message this app or another one sent needs
 * none; a terminal-typed one says where it was typed. A34: a message another
 * agent filed never reaches this row — `AgentMessageRow` draws it on the
 * agent's side instead. A35: the one prompt the device wrote for the person,
 * once the usage limit reset, says so.
 */
function originLabel(source: UserMessageEvent['source']): string | null {
  if (source === 'terminal') return strings.chat.fromTerminal;
  if (source === 'resume') return strings.chat.fromResume;
  return null;
}

/** What is said of a send the device has not confirmed, re-read on a slow clock. */
function PendingChip({ block }: { block: OptimisticBlock }) {
  const now = useNow(5_000);
  const send = useOutbox((s) => s.pending[block.id]);
  const upload = useUploads((s) => s.uploads[block.id]);
  if (upload) return <UploadLine messageId={block.id} upload={upload} />;
  return <span className="delivery-chip">{pendingLabel(block, send, now)}</span>;
}

/**
 * A14: a steered message is accepted at once but only reaches the agent at its
 * next step, so it says so instead of counting the seconds towards a delivery
 * problem it does not have. Any other is unconfirmed as soon as the page offers
 * its Retry, and once it has waited a minute for an answer. A Retry starts over.
 */
function pendingLabel(block: OptimisticBlock, send: PendingSend | undefined, now: number): string {
  if (block.accepted === 'steered') return strings.chat.steering;
  const offered = send !== undefined && send.error !== null;
  if (offered || isUnconfirmed({ ...block, at: send?.at ?? block.at }, now)) {
    return strings.composer.deliveryUnconfirmed;
  }
  return strings.chat.sending;
}
