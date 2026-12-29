import { strings } from '../strings';
import { LostWords } from './LostWords';
import './loading.css';

interface Props {
  /** The page says elsewhere that the connection is lost. */
  quiet?: boolean;
  /** How many hundredths of it are here, where that is known. */
  progress?: number | null;
}

/**
 * Stands where a list, or what a list decides, will be while the gateway has
 * not sent it: nothing at first, then the app's spinner, and under it why it
 * takes so long once the connection is lost. Nobody knows yet what is there and
 * what is not, so it says neither.
 */
export function Loading({ quiet = false, progress = null }: Props) {
  return (
    <div className="loading">
      <span className="spinner" aria-hidden />
      <span className="sr-only">{strings.common.loading}</span>
      {progress === null ? null : <p className="loading-progress">{progress}%</p>}
      {quiet || progress !== null ? null : <LostWords className="loading-lost" />}
    </div>
  );
}
