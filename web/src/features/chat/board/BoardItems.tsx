/**
 * A62 — the board's items under Doing, To do and Done recently, each one line of
 * plain text that wraps, behind its mark (`ItemGlyph`), with done items in a
 * lighter grey. The text is the model's and the conversation's, so it is drawn as
 * text and nothing else: no Markdown, no links, no markup.
 */
import { useId } from 'react';
import type { Board, BoardItemStatus } from '../../../protocol/types';
import { strings } from '../../../strings';
import { ItemGlyph } from '../header/ItemGlyph';
import { groupsOf, type BoardGroup } from './boardView';

const groupTitle = (status: BoardItemStatus): string => strings.chat.board[status];

export function BoardItems({ board }: { board: Board }) {
  return (
    <div className="board-scroll">
      {groupsOf(board).map((group) => (
        <Group key={group.status} group={group} />
      ))}
    </div>
  );
}

function Group({ group }: { group: BoardGroup }) {
  const titleId = useId();
  return (
    <div className="board-group">
      <h3 className="board-group-title" id={titleId}>
        {groupTitle(group.status)}
      </h3>
      <ul className="board-items" aria-labelledby={titleId}>
        {group.items.map((item) => (
          <li key={item.id} className={`board-item ${item.status}`}>
            <ItemGlyph status={item.status} />
            <span className="board-item-text">{item.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
