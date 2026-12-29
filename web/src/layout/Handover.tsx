import { matchPath, Navigate, useLocation } from 'react-router';

/** Addresses of what is one account's: a conversation, a computer, a link that adds one. */
const OWNED = ['/sessions/:deviceId/:sessionId', '/devices/:deviceId/*', '/pair'];

/**
 * The browser turned out to be signed in as somebody else than this tab was. Nothing of the last
 * person's is drawn while `App` empties the tab and asks the gateway who the new one is, and an
 * address of something of theirs is left: at best it would say that this is gone, and a `/pair` link
 * would add the last person's computer to the new account.
 */
export function Handover() {
  const { pathname } = useLocation();
  return (
    <>
      {OWNED.some((path) => matchPath(path, pathname) !== null) ? <Navigate to="/" replace /> : null}
      <div className="boot" aria-busy="true" />
    </>
  );
}
