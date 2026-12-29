/**
 * A33 — one agent on a device page: its mark, its name and version, how it is
 * signed in, and what is left of the windows of every account.
 *
 * Nothing is drawn for what the agent does not report. An agent whose
 * `accounts` is absent came from a device that never looked, and says nothing
 * at all; an empty list is an agent installed and signed in nowhere. A key has
 * no meter, because a key has no plan window to measure.
 */
import { AgentDisc } from '../../components/AgentDisc';
import type { AgentAccount, AgentInfo } from '../../protocol/types';
import type { DeviceReading } from '../../stores/quota';
import { agentLabel, strings } from '../../strings';
import { signInFacts, windowsOf } from './accounts';
import { QuotaMeter } from './QuotaMeter';
import type { QuotaStatus } from './useDeviceQuota';

interface Props {
  agent: AgentInfo;
  /** The accounts to draw: the fresh reply's when it has arrived, else the stored ones. */
  accounts: AgentAccount[] | undefined;
  /** What the device last said of every window it has. */
  reading: DeviceReading | undefined;
  status: QuotaStatus;
  /** Why the request for fresh windows failed, when it did. */
  error: string | null;
  now: number;
}

export function AgentCard({ agent, accounts, reading, status, error, now }: Props) {
  return (
    <li className="device-page-agent group-card glass-flat squircle">
      <AgentDisc agent={agent.agent} />
      <div className="device-page-agent-lines">
        <div className="device-page-agent-head">
          <h2 className="device-page-agent-name">{agentLabel(agent.agent)}</h2>
          {agent.version ? (
            <span className="device-page-agent-version">{agent.version}</span>
          ) : null}
        </div>

        {accounts === undefined ? null : accounts.length === 0 ? (
          <p className="device-page-signin">{strings.devicePage.notSignedIn}</p>
        ) : (
          <ul className="device-page-accounts">
            {accounts.map((account, index) => (
              <li key={`${account.provider}-${account.method}-${index}`}>
                <p className="device-page-signin facts">
                  {signInFacts(account).map((fact, i) => (
                    <span key={i}>{fact}</span>
                  ))}
                </p>
                <Quota
                  account={account}
                  windows={windowsOf(reading, agent.agent, account)}
                  status={status}
                  error={error}
                  now={now}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

interface QuotaProps {
  account: AgentAccount;
  windows: ReturnType<typeof windowsOf>;
  status: QuotaStatus;
  error: string | null;
  now: number;
}

/** The meters, or the one line that stands where they would have been. */
function Quota({ account, windows, status, error, now }: QuotaProps) {
  if (account.method === 'api_key') return null;
  if (status === 'checking') return <p className="device-page-note">{strings.devicePage.checking}</p>;
  if (status === 'offline') {
    return <p className="device-page-note">{strings.devicePage.offlineQuota}</p>;
  }
  if (status === 'failed') return <p className="device-page-note">{error}</p>;
  if (account.limits_error) return <p className="device-page-note">{account.limits_error}</p>;
  if (windows.length === 0) return null;
  return (
    <ul className="device-page-meters">
      {windows.map((window) => (
        <QuotaMeter key={`${window.minutes}/${window.scope ?? ''}`} window={window} now={now} />
      ))}
    </ul>
  );
}
