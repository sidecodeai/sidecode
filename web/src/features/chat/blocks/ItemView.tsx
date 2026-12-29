import type { TimelineItem } from '../../../stores/timeline';
import type { TimelineHandlers } from '../timelineHandlers';
import { AgentMessageRow } from './AgentMessageRow';
import { ApprovalCard } from './ApprovalCard';
import { CommandRow } from './CommandRow';
import { ErrorRow } from './ErrorRow';
import { NoticeRow, ResumeRow, TurnEndRow } from './NoticeRow';
import { QuestionCard } from './QuestionCard';
import { Reply } from './Reply';
import { UserMessageRow } from './UserMessageRow';

/** Any row that is not one of the agent's steps: a message, a card, a notice, a command's answer. */
export function ItemView({ item, handlers }: { item: TimelineItem; handlers: TimelineHandlers }) {
  const { event } = item;
  switch (event.kind) {
    case 'user_message':
      // A34: nobody typed an agent's words, so they are never in the person's bubble.
      if (event.source === 'agent') return <AgentMessageRow event={event} />;
      return <UserMessageRow event={event} pending={item.pending} />;
    case 'assistant_text':
      return <Reply text={event.text ?? ''} />;
    case 'tool_call':
      return <CommandRow item={item} handlers={handlers} />;
    case 'approval':
      return <ApprovalCard event={event} sessionKey={handlers.sessionKey} onDecide={handlers.onApprove} />;
    case 'question':
      return <QuestionCard event={event} sessionKey={handlers.sessionKey} onAnswer={handlers.onAnswer} />;
    case 'notice':
      return <NoticeRow event={event} />;
    case 'error':
      return <ErrorRow item={item} event={event} />;
    case 'turn_completed':
      return <TurnEndRow event={event} />;
    case 'resume':
      return <ResumeRow event={event} />;
    default:
      return null;
  }
}
