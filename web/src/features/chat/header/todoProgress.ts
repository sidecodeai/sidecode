import type { Session, TodoItem } from '../../../protocol/types';

export interface TodoProgress {
  done: number;
  total: number;
}

/**
 * How far the agent is through its list: counted from the items once the conversation has them,
 * and before that what the session's summary says. Null where there is no list.
 */
export function todoProgress(session: Session, todos: TodoItem[]): TodoProgress | null {
  if (todos.length > 0) {
    return { done: todos.filter((todo) => todo.status === 'completed').length, total: todos.length };
  }
  return session.todos && session.todos.total > 0 ? session.todos : null;
}
