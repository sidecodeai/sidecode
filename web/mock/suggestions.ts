/**
 * A83 — the replies the mock gateway suggests, with no model behind them. "Fix
 * flaky auth test" has one once its turn has finished with what it set out to
 * do, in the language the account reads the app in; every other end of a turn,
 * there and in every other conversation, leaves nothing plain to answer. The
 * account's `suggestions` decides as on the gateway. Pure, so the rules can be
 * read and tested without a socket; `server.ts` sends the reply.
 */
import type { SuggestionResult } from '../src/protocol/frames';
import type { InterfaceLanguage, Session, SessionEvent } from '../src/protocol/types';
import { FINISHED } from './script';

/** The conversation with a reply to suggest. */
export const DEMO_SUGGESTION_SESSION = 'ses-flaky';

/** What a person may say to `FINISHED`. */
export const SUGGESTED: Record<InterfaceLanguage, string> = {
  en: 'Good, run the full suite and commit it',
  'zh-Hans': '好，跑一遍完整测试，然后提交',
};

interface Asked {
  /** The account's `suggestions`. */
  on: boolean;
  session: Pick<Session, 'session_id' | 'state' | 'queued'>;
  events: readonly SessionEvent[];
  language: InterfaceLanguage;
}

const nothing = (reason: string): SuggestionResult => ({ text: null, reason });

/** The answer to `suggestion.get`. */
export function suggestionFor({ on, session, events, language }: Asked): SuggestionResult {
  if (!on) return nothing('off');
  const said = events.findLast((event) => event.kind === 'assistant_text');
  if (session.state !== 'idle' || session.queued > 0 || said === undefined) return nothing('not_waiting');
  const finished = session.session_id === DEMO_SUGGESTION_SESSION && said.text === FINISHED;
  return finished ? { text: SUGGESTED[language], reason: null } : nothing('none');
}
