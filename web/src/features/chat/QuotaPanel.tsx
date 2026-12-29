import { useEffect, type KeyboardEvent, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { AgentLogo } from '../../components/AgentLogo';
import type { Align } from '../../components/popoverPlacement';
import { useAnchoredPanel } from '../../components/useAnchoredPanel';
import { relativeAgo } from '../../lib/format';
import { useNow } from '../../lib/useNow';
import { useQuota, type DeviceReading, type QuotaAccount } from '../../stores/quota';
import { agentLabel, strings } from '../../strings';
import { orderAccounts } from './quotaRings';
import { accountNote, hasDetails } from './quotaText';
import { WindowLeft } from './WindowLeft';
import '../../components/popover.css';

interface Props {
  id: string;
  /** The capsule the panel belongs to. */
  anchor: RefObject<HTMLButtonElement | null>;
  /** The edge the two share: whichever keeps the panel over the sidebar. */
  align: Align;
  deviceId: string;
  reading: DeviceReading;
  /** The agent of the conversation beside the list, whose accounts come first. */
  agent: string | null;
  online: boolean;
  /** Whether the last request for a newer reading came back empty-handed. */
  failed: boolean;
  onClose: (returnFocus: boolean) => void;
}

/**
 * What is left, account by account and window by window, the ones confined to a
 * model included, and how old the reading is. It takes the focus when it opens,
 * so that a screen reader reads it out, and hands it back to the capsule; there
 * is nothing in it to reach, so Tab closes it as Escape does.
 */
export function QuotaPanel(props: Props) {
  const { id, anchor, align, deviceId, reading, agent, online, failed, onClose } = props;
  const panel = useAnchoredPanel({ anchor, side: 'bottom', align, onClose });
  const asking = useQuota((s) => s.pending[deviceId] === true);
  const now = useNow(30_000);
  const accounts = orderAccounts(reading.accounts, agent).filter(hasDetails);

  useEffect(() => panel.current?.focus({ preventScroll: true }), [panel]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== 'Tab') return;
    e.preventDefault();
    onClose(true);
  };

  return createPortal(
    <div
      ref={panel}
      id={id}
      className="popover-panel quota-panel"
      role="dialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-body`}
      tabIndex={-1}
      onKeyDown={onKeyDown}
    >
      <h2 className="quota-title" id={`${id}-title`}>
        {strings.quota.title}
      </h2>
      <div id={`${id}-body`}>
        {accounts.length === 0 ? <p className="quota-left-line">{strings.quota.none}</p> : null}
        {accounts.map((account, i) => (
          <AccountQuota key={i} account={account} note={accountNote(account, accounts)} now={now} />
        ))}
        <div className="quota-age" role="status">
          {online ? null : <p>{strings.compose.offline}</p>}
          {online && failed && !asking ? <p>{strings.quota.failed}</p> : null}
          <p>{asking ? strings.quota.reading : strings.quota.readAt(relativeAgo(reading.at, now))}</p>
        </div>
      </div>
    </div>,
    document.body,
  );
}

interface AccountProps {
  account: QuotaAccount;
  /** The plan, or whatever else tells this account from another of the same agent. */
  note: string;
  now: number;
}

function AccountQuota({ account, note, now }: AccountProps) {
  return (
    <section className="quota-account">
      <h3 className="quota-account-name">
        <AgentLogo agent={account.agent} />
        <span>{agentLabel(account.agent)}</span>
        {note === '' ? null : <small>{note}</small>}
      </h3>
      {account.error === undefined ? null : <p className="quota-left-line">{strings.quota.failed}</p>}
      {account.windows.map((window) => (
        <div key={`${window.minutes}/${window.scope ?? ''}`} className="quota-left-line">
          <WindowLeft window={window} now={now} />
        </div>
      ))}
    </section>
  );
}
