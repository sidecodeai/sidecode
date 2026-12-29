import type { QuestionAnswers } from '../../protocol/types';

/** What a row of the transcript can ask for. The object keeps its identity, so that rows can be memoised on it. */
export interface TimelineHandlers {
  /** The conversation, as `<device>/<session>`, for what the cards keep of it. */
  sessionKey: string;
  onOpenFull: (blockId: string) => Promise<void>;
  onApprove: (requestId: string, optionId: string, message?: string) => Promise<void>;
  onAnswer: (requestId: string, answers: QuestionAnswers) => Promise<void>;
}
