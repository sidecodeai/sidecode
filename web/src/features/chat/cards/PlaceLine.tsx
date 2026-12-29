import { ChevronRight } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { tildePath } from '../../../lib/format';
import { strings } from '../../../strings';
import { VisiblePath, VisibleText } from './VisibleText';

interface Props {
  device: string | null;
  cwd: string | null;
  /** All the tool was given, as it came, where the card leaves something out that makes no difference. */
  details?: ReactNode;
}

/** Where it would happen: the computer and the folder, with the request as it came behind a word. */
export function PlaceLine({ device, cwd, details }: Props) {
  const [open, setOpen] = useState(false);
  if (device === null && cwd === null && !details) return null;
  return (
    <>
      <div className="ask-place">
        <span className="facts">
          {device === null ? null : (
            <span>
              <VisibleText text={device} />
            </span>
          )}
          {cwd === null ? null : (
            <span>
              <VisiblePath path={tildePath(cwd)} />
            </span>
          )}
        </span>
        {details ? (
          <button
            type="button"
            className="ask-details-toggle"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            {strings.approvals.details}
            <ChevronRight aria-hidden />
          </button>
        ) : null}
      </div>
      {open ? <div className="ask-details">{details}</div> : null}
    </>
  );
}
