import { BreakablePath } from '../../../components/BreakablePath';
import { textRuns } from './textRuns';

/** Text with nothing hidden in it: a character nobody could see is drawn as its code point. */
export function VisibleText({ text }: { text: string }) {
  return textRuns(text).map((run, index) =>
    run.hidden ? (
      <span key={index} className="ask-unseen">
        {run.text}
      </span>
    ) : (
      run.text
    ),
  );
}

/** The same for a path, the lines of which end between its names (`BreakablePath`). */
export function VisiblePath({ path }: { path: string }) {
  return <BreakablePath path={path} draw={(name) => <VisibleText text={name} />} />;
}
