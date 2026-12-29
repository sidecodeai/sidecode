/**
 * A71 — `/connect`, where an app sends the browser to connect it to the
 * account through MCP: one light card in the middle of the canvas. The app's
 * spinner while the gateway reads the request; the question once it is valid
 * (`ConnectRequest`); for a request it will not trust, the one sentence that
 * says so and nothing else. Signed out, the app's routes have already sent the
 * browser to the login card, which comes back here with the same query.
 */
import { useLocation } from 'react-router';
import { Button } from '../../components/Button';
import { CardHead } from '../../layout/CardHead';
import { strings } from '../../strings';
import { ConnectRequest } from './ConnectRequest';
import { useConnectRequest, type ConnectView } from './useConnectRequest';
import './connect.css';

export function ConnectPage() {
  const { search } = useLocation();
  // A new query is a new request, asked about from the start.
  return <ConnectScreen key={search} search={search} />;
}

function ConnectScreen({ search }: { search: string }) {
  const { view, setView, retry } = useConnectRequest(search);

  if (view.kind === 'loading' || view.kind === 'leaving') {
    return (
      <main className="connect" aria-busy="true">
        <span className="spinner" aria-hidden />
        <span className="sr-only">{strings.common.loading}</span>
      </main>
    );
  }

  return (
    <main className="connect">
      <div className="connect-card page-card sheet squircle">
        <CardHead title={view.kind === 'ready' ? strings.connect.title(view.client.name) : null} />
        <ConnectBody view={view} retry={retry} setView={setView} />
      </div>
    </main>
  );
}

interface BodyProps {
  view: Exclude<ConnectView, { kind: 'loading' | 'leaving' }>;
  retry: () => void;
  setView: (view: ConnectView) => void;
}

function ConnectBody({ view, retry, setView }: BodyProps) {
  if (view.kind === 'invalid') {
    return (
      <p className="connect-notice" role="alert">
        {strings.connect.invalid}
      </p>
    );
  }
  if (view.kind === 'failed') {
    return (
      <>
        <p className="connect-notice" role="alert">
          {strings.errors.generic}
        </p>
        <div className="connect-actions">
          <Button onClick={retry}>{strings.common.retry}</Button>
        </div>
      </>
    );
  }
  return (
    <ConnectRequest
      request={view.request}
      client={view.client}
      account={view.account}
      onLeaving={() => setView({ kind: 'leaving' })}
      onInvalid={() => setView({ kind: 'invalid' })}
    />
  );
}
