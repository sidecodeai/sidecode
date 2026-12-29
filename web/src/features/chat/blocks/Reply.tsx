import { cx } from '../../../lib/cx';
import { strings } from '../../../strings';
import { MarkdownText } from '../MarkdownText';
import { CopyWhole } from './CopyWhole';

/** What the agent says, in its bubble: as wide as its words, and as the column where it holds code or a table. */
export function Reply({ text }: { text: string }) {
  return (
    <div className={cx('reply squircle', isOneLine(text) && 'one')}>
      <MarkdownText text={text} />
      {text.trim() === '' ? null : (
        <CopyWhole text={text} label={strings.chat.copyReply} corner="right" />
      )}
    </div>
  );
}

/** How many letters fit on one line of the bubble; a Chinese character takes the room of two. */
const LINE_LETTERS = 78;

/** A bubble of one line is a capsule, whose ends are half circles rather than drawn-out corners. */
function isOneLine(text: string): boolean {
  if (text.trim().includes('\n')) return false;
  const wide = text.match(/[\u2e80-\uffef]/g)?.length ?? 0;
  return text.length + wide <= LINE_LETTERS;
}
