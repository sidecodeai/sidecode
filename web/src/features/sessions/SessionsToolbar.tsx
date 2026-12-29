import { strings } from '../../strings';
import { SessionFilters } from './SessionFilters';
import { SessionSearch } from './SessionSearch';

interface Props {
  query: string;
  onQuery: (query: string) => void;
  deviceFilter: string | null;
  onDeviceFilter: (deviceId: string | null) => void;
}

/**
 * The search and the filters over the Sessions page. The capsule is an element
 * of its own under them: they share it where they fit on one line, and on a
 * phone it is the search's alone.
 */
export function SessionsToolbar({ query, onQuery, ...device }: Props) {
  return (
    <div className="sessions-toolbar">
      <span className="sessions-capsule glass-flat" aria-hidden />
      <SessionSearch
        className="sessions-search"
        label={strings.sessions.searchPlaceholder}
        query={query}
        onQuery={onQuery}
      />
      <SessionFilters {...device} />
    </div>
  );
}
