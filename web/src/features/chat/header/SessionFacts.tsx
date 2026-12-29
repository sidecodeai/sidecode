import type { ReactNode } from 'react';
import { BreakablePath } from '../../../components/BreakablePath';
import { compactNumber, tildePath } from '../../../lib/format';
import type { Device, Session, Usage } from '../../../protocol/types';
import { strings } from '../../../strings';

interface Props {
  id: string;
  session: Session;
  /** Null once the computer is no longer the account's. */
  device: Device | null;
}

/** Where the session is and how much it has used, at the head of its menu. */
export function SessionFacts({ id, session, device }: Props) {
  const tokens = session.usage?.total_tokens ?? 0;
  const context = contextUse(session.usage);
  return (
    <dl className="chat-facts" id={id}>
      <Fact name={strings.bar.device}>
        <span className="facts">
          <span>{device?.name ?? session.device_id}</span>
          {device?.online ? null : <span className="chat-fact-aside">{strings.list.offline}</span>}
        </span>
      </Fact>
      <Fact name={strings.bar.folder}>
        <BreakablePath path={tildePath(session.cwd)} />
      </Fact>
      {session.git?.branch ? <Fact name={strings.bar.branch}>{session.git.branch}</Fact> : null}
      {tokens > 0 ? <Fact name={strings.bar.usage}>{compactNumber(tokens)}</Fact> : null}
      {context === null ? null : <Fact name={strings.bar.context}>{context}</Fact>}
    </dl>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="chat-fact">
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** "61.0k / 200k · 31%"; nothing from an agent that does not say both. */
function contextUse(usage: Usage | null): string | null {
  const used = usage?.context_used;
  const window = usage?.context_window;
  if (!used || !window) return null;
  return `${compactNumber(used)} / ${compactNumber(window)} · ${Math.round((used / window) * 100)}%`;
}
