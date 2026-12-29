import { memo, useContext } from 'react';
import { Ellipsis } from 'lucide-react';
import { HintRow } from '../../../components/HintRow';
import { strings } from '../../../strings';
import type { EarlierRow } from '../foldRows';
import { mark, OpenedContext, unmark } from '../openedSteps';

/** The line that stands for the beginning of a long run of steps, and brings it back. */
export const EarlierSteps = memo(function EarlierSteps({ count, open, mark: of }: Pick<EarlierRow, 'count' | 'open' | 'mark'>) {
  const store = useContext(OpenedContext);
  return (
    <HintRow
      icon={<Ellipsis size={16} aria-hidden />}
      expanded={open}
      onToggle={() => (open ? unmark(store, 'runs', [of]) : mark(store, 'runs', of))}
    >
      {strings.steps.earlier(count)}
    </HintRow>
  );
});
