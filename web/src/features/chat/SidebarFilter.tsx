import { useLayoutEffect, useRef, type RefObject } from 'react';
import { useSessions } from '../../stores/sessions';
import { agentLabel, strings } from '../../strings';

/**
 * That the sidebar's list is narrowed to one agent, and the way back, as the
 * first line of that list. The filter is chosen on the Sessions page, and
 * nothing else beside a conversation would say that it is on.
 */
export function SidebarFilter({ list }: { list: RefObject<HTMLElement | null> }) {
  const agent = useSessions((s) => s.agentFilter);
  const setAgentFilter = useSessions((s) => s.setAgentFilter);
  const takenOff = useRef(false);

  // The line goes with the filter, so the focus moves on to what the list then begins with.
  useLayoutEffect(() => {
    if (!takenOff.current) return;
    takenOff.current = false;
    list.current?.querySelector('button')?.focus({ preventScroll: true });
  }, [agent, list]);

  if (agent === null) return null;
  return (
    <p className="sidebar-filter">
      {strings.sessions.onlyAgent(agentLabel(agent))}
      {' · '}
      <button
        type="button"
        className="link-btn"
        onClick={() => {
          takenOff.current = true;
          setAgentFilter(null);
        }}
      >
        {strings.sessions.showAll}
      </button>
    </p>
  );
}
