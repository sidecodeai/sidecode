import type { Subagent, Subagents } from '../../../protocol/types';
import { strings } from '../../../strings';
import { useElapsed } from '../useElapsed';
import { ItemGlyph, type ItemStatus } from './ItemGlyph';
import './subagentPanel.css';

/** A waiting one is hollow, as a task nobody has begun is; one that ended any way but well has no check. */
const GLYPH: Record<Subagent['state'], ItemStatus> = {
  working: 'doing',
  idle: 'todo',
  done: 'done',
  failed: 'todo',
  stopped: 'todo',
};

/**
 * The agents this session's agent put to work (A76), those at work first: who each is, what it was
 * asked, and how long it has been at it or how it ended. There is nothing to press: they answer to
 * their own agent, not to the person.
 */
export function SubagentPanel({ subagents }: { subagents: Subagents }) {
  const { working, items } = subagents;
  return (
    <div className="subagent-panel">
      <div className="todo-head">
        <h2 className="todo-title">{strings.bar.subagents}</h2>
        <span className="todo-count">
          {working > 0 ? strings.subagents.working(working) : strings.subagents.noneWorking}
        </span>
      </div>
      <ul className="todo-items">
        {items.map((agent) => (
          <Row key={agent.id} agent={agent} />
        ))}
      </ul>
    </div>
  );
}

function Row({ agent }: { agent: Subagent }) {
  const word = strings.subagents.states[agent.state];
  const working = agent.state === 'working';
  // Its task stands for a name it was not given.
  const name = agent.name || agent.task || strings.subagents.unnamed;
  return (
    <li className="subagent-item" data-state={agent.state}>
      <ItemGlyph status={GLYPH[agent.state]} label={working ? word : undefined} />
      <span className="subagent-words">
        <span className="subagent-head">
          <span className="subagent-name">{name}</span>
          <span className="subagent-when">
            {working && agent.started_at !== null ? <Elapsed since={agent.started_at} /> : working ? null : word}
          </span>
        </span>
        {agent.name && agent.task ? <span className="subagent-task">{agent.task}</span> : null}
      </span>
    </li>
  );
}

function Elapsed({ since }: { since: number }) {
  return useElapsed(since);
}
