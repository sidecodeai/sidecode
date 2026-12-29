import type { ChatSession } from '../../stores/chat';
import { ownMessages } from './anchor';

/**
 * Whether nothing of a conversation can be shown yet: its newest page was not
 * read, and no reading of it has failed. Rows that live events bring in the
 * meantime wait for that page, which would push them down as it came. What the
 * person said themselves does not wait: a message just sent stays in sight.
 */
export function isAwaited(chat: ChatSession | undefined): boolean {
  if (chat === undefined) return true;
  if (chat.historyLoaded || chat.error !== null) return false;
  return chat.timeline.optimistic.length === 0 && ownMessages(chat.timeline).length === 0;
}
