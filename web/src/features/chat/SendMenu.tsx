import { Ellipsis } from 'lucide-react';
import { Popover } from '../../components/Popover';
import { strings } from '../../strings';
import './composerWord.css';

/** The turn that is under way and can be ended from here. */
export interface StoppableTurn {
  /** End the turn and send what the field holds instead; null where that cannot be done. */
  onInterrupt: (() => void) | null;
  /** A Stop is on its way to the device. */
  stopping: boolean;
  onStop: () => void;
}

/**
 * What the round button has no room for while a turn is under way and it is not
 * Stop itself: Stop stays two presses away whatever the button is doing.
 */
export function SendMenu({ onInterrupt, stopping, onStop }: StoppableTurn) {
  const s = strings.compose;
  return (
    <Popover
      align="end"
      side="top"
      chevron={false}
      ariaLabel={s.more}
      className="composer-anchor"
      triggerClassName="composer-more"
      label={
        stopping ? <span className="spinner" aria-hidden /> : <Ellipsis size={18} aria-hidden />
      }
    >
      {(close) => (
        <ul className="menu">
          {onInterrupt ? (
            <li>
              <button
                type="button"
                className="menu-item"
                onClick={() => {
                  close();
                  onInterrupt();
                }}
              >
                <span className="menu-label">{s.now}</span>
              </button>
            </li>
          ) : null}
          <li>
            <button
              type="button"
              className="menu-item"
              disabled={stopping}
              onClick={() => {
                close();
                onStop();
              }}
            >
              <span className="menu-label">{stopping ? s.stopping : s.stop}</span>
            </button>
          </li>
        </ul>
      )}
    </Popover>
  );
}
