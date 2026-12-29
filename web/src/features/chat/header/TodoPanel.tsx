import type { TodoItem } from '../../../protocol/types';
import { strings } from '../../../strings';
import { ItemGlyph, type ItemStatus } from './ItemGlyph';
import type { TodoProgress } from './todoProgress';
import './todoPanel.css';

interface Props {
  todos: TodoItem[];
  progress: TodoProgress;
}

/** Anything an agent says that is neither under way nor done is still to do. */
function statusOf(todo: TodoItem): ItemStatus {
  if (todo.status === 'completed') return 'done';
  return todo.status === 'in_progress' ? 'doing' : 'todo';
}

const statusWord = (status: ItemStatus): string =>
  ({ todo: strings.chat.board.todo, doing: strings.chat.board.doing, done: strings.common.done })[status];

/** The agent's own list, in its order. Its items are the agent's words, drawn as plain text. */
export function TodoPanel({ todos, progress }: Props) {
  return (
    <div className="todo-panel">
      <div className="todo-head">
        <h2 className="todo-title">{strings.bar.todos}</h2>
        <span className="todo-count">
          {progress.done}/{progress.total}
        </span>
      </div>
      <ul className="todo-items">
        {todos.map((todo) => {
          const status = statusOf(todo);
          return (
            <li key={todo.id} className="todo-item" data-status={status}>
              <ItemGlyph status={status} label={statusWord(status)} />
              <span className="todo-text">{todo.text}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
