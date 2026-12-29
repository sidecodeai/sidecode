import { useContext, useState } from 'react';
import { useChat } from '../../../stores/chat';
import { strings } from '../../../strings';
import { mark, OpenedContext, unmark, useOpened } from '../openedSteps';

/**
 * The device cut the request to fit its frame, so what the card shows is not all
 * the agent would do. This says so and asks for the whole of it, which then
 * takes the cut one's place in the card.
 *
 * The transcript is told of it as it is for a step (`openedSteps.ts`). The reader
 * asked for what makes the card longer, and has to be left where the card is;
 * whoever is at the end would be taken to the new one, past the start of it.
 */
export function CutNote({ sessionKey, blockId }: { sessionKey: string; blockId: string }) {
  const opened = useContext(OpenedContext);
  const fetching = useOpened((all) => all.fetching.has(blockId));
  const [failed, setFailed] = useState(false);
  const openAll = (): void => {
    setFailed(false);
    mark(opened, 'fetching', blockId);
    void useChat
      .getState()
      .expandBlock(sessionKey, blockId)
      .catch(() => setFailed(true))
      .finally(() => unmark(opened, 'fetching', [blockId]));
  };
  return (
    <p className="ask-note">
      <span className="facts">
        <span className="ask-warning">{strings.approvals.cut}</span>
        <span>
          <button type="button" className="ask-link" disabled={fetching} onClick={openAll}>
            <span style={fetching ? { visibility: 'hidden' } : undefined}>{strings.steps.openAll}</span>
            {fetching ? <span>{strings.common.loading}</span> : null}
          </button>
        </span>
        {failed ? (
          <span>
            <span className="ask-failed" role="alert">
              {strings.errors.expandFailed}
            </span>
          </span>
        ) : null}
      </span>
    </p>
  );
}
