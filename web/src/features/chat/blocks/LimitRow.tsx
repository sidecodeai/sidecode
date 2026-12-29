import { useContext } from 'react';
import { Clock } from 'lucide-react';
import { HintRow } from '../../../components/HintRow';
import { stopSentence, type LimitRow as Row } from '../limitStop';
import { mark, OpenedContext, unmark, useOpened } from '../openedSteps';
import { ErrorLine, ResumeRow, TurnEndRow } from './NoticeRow';

/**
 * A turn the usage limit ended, in the sentence the list of sessions has for it.
 * It opens as a row of steps does, to the lines it stands for, where there are
 * more of them than the end of the turn, which says the same.
 */
export function LimitRow({ row }: { row: Row }) {
  const { errors, end, resumes } = row;
  const store = useContext(OpenedContext);
  const open = useOpened(({ lists }) => lists.has(end.key));
  const toggle = (): void => (open ? unmark(store, 'lists', [end.key]) : mark(store, 'lists', end.key));
  const opens = errors.length + resumes.length > 0;
  return (
    <div className="step">
      <HintRow
        icon={<Clock />}
        className="limit-line"
        expanded={open}
        onToggle={opens ? toggle : undefined}
      >
        {stopSentence(row)}
      </HintRow>
      {opens && open ? (
        <div className="step-list">
          {errors.map(({ key, event }) => (
            <ErrorLine key={key} event={event} />
          ))}
          <TurnEndRow event={end.event} />
          {resumes.map(({ key, event }) => (
            <ResumeRow key={key} event={event} />
          ))}
        </div>
      ) : null}
    </div>
  );
}
