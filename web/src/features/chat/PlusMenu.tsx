import type { ReactNode } from 'react';
import { History, Paperclip, Plus } from 'lucide-react';
import { Popover } from '../../components/Popover';
import { strings } from '../../strings';
import './composerWord.css';
import './plusMenu.css';

/** The way to the list of earlier messages. */
export interface EarlierEntry {
  /** Words of a dictation are on their way into the field, which has to wait for them. */
  disabled: boolean;
  onOpen: () => void;
}

interface Props {
  disabled: boolean;
  /** Opens the browser's dialog for files; null where the agent takes none. */
  onFiles: (() => void) | null;
  earlier: EarlierEntry;
}

/** The plus on a touch screen, which has no keys to walk through what was sent with. */
export function PlusMenu({ disabled, onFiles, earlier }: Props) {
  return (
    <Popover
      align="start"
      side="top"
      chevron={false}
      ariaLabel={strings.compose.add}
      className="composer-anchor"
      triggerClassName="composer-plus"
      disabled={disabled}
      label={<Plus aria-hidden />}
    >
      {(close) => {
        const item = (icon: ReactNode, label: string, onPress: () => void, isDisabled = false) => (
          <li>
            <button
              type="button"
              className="menu-item"
              disabled={isDisabled}
              onClick={() => {
                close();
                onPress();
              }}
            >
              {icon}
              <span className="menu-label">{label}</span>
            </button>
          </li>
        );
        return (
          <ul className="menu plus-menu">
            {onFiles ? item(<Paperclip aria-hidden />, strings.compose.attach, onFiles) : null}
            {item(<History aria-hidden />, strings.compose.earlier, earlier.onOpen, earlier.disabled)}
          </ul>
        );
      }}
    </Popover>
  );
}
