/**
 * One connected app: its name, marked Unverified when the gateway could not
 * read who publishes it, then its host and when it was connected and last
 * used, in the interface language; Disconnect at the trailing edge. An access
 * token (Addendum 2) has no host and is never verified: it is marked Access
 * token instead, and says when it expires.
 */
import { useId } from 'react';
import type { ConnectedApp } from '../../lib/api';
import { cx } from '../../lib/cx';
import { formatTimestamp } from '../../lib/intl';
import { strings } from '../../strings';

interface Props {
  app: ConnectedApp;
  onDisconnect: () => void;
}

export function ConnectedAppRow({ app, onDisconnect }: Props) {
  const nameId = useId();
  const s = strings.connectedApps;
  const token = app.kind === 'token';
  const badge = token ? s.accessToken : app.verified ? null : s.unverified;

  return (
    <li className="settings-row">
      <span className="settings-row-text">
        <span className="settings-row-title connected-apps-title">
          <span id={nameId} className="connected-apps-name">
            {app.name}
          </span>
          {badge ? <span className={cx('badge', !token && 'warn')}>{badge}</span> : null}
        </span>
        <span className="settings-row-sentence connected-apps-facts">
          {facts(app).map((fact) => (
            <span key={fact} className={fact === app.host ? 'connected-apps-host' : undefined}>
              {fact}
            </span>
          ))}
        </span>
      </span>
      <span className="settings-control">
        <button
          type="button"
          className="connected-apps-disconnect btn small"
          aria-describedby={nameId}
          onClick={onDisconnect}
        >
          {s.disconnect}
        </button>
      </span>
    </li>
  );
}

/** The host where there is one, when it was connected and last used, and when a token expires. */
function facts(app: ConnectedApp): string[] {
  const s = strings.connectedApps;
  const lastUsed = app.last_used_at === null ? s.notUsed : s.lastUsed(formatTimestamp(app.last_used_at));
  return [
    ...(app.kind === 'oauth' && app.host ? [app.host] : []),
    s.connected(formatTimestamp(app.created_at)),
    lastUsed,
    ...(app.kind === 'token' && app.expires_at !== null ? [s.expires(formatTimestamp(app.expires_at))] : []),
  ];
}
