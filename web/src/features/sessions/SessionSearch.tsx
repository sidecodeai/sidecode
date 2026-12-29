import type { Ref } from 'react';
import { Search } from 'lucide-react';
import { cx } from '../../lib/cx';
import './sessionSearch.css';

interface Props {
  /** What it searches, which is also what it says while it is empty. */
  label: string;
  query: string;
  onQuery: (query: string) => void;
  className?: string;
  ref?: Ref<HTMLInputElement>;
}

/** The search of a list of sessions: a magnifier and a field, on whatever the list lays them on. */
export function SessionSearch({ label, query, onQuery, className, ref }: Props) {
  return (
    <label className={cx('session-search', className)}>
      <Search aria-hidden />
      <input
        ref={ref}
        type="search"
        value={query}
        placeholder={label}
        aria-label={label}
        onChange={(e) => onQuery(e.target.value)}
      />
    </label>
  );
}
