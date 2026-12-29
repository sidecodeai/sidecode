import { lazy, useCallback, useEffect, useLayoutEffect, type ReactNode } from 'react';
import { Route, Routes, useLocation, useNavigate } from 'react-router';
import { ChunkBoundary } from './components/ChunkBoundary';
import { AppLayout } from './layout/AppLayout';
import { Handover } from './layout/Handover';
import { Landing } from './layout/Landing';
import { LoginPage } from './features/login/LoginPage';
import { DevicePage } from './features/devices/DevicePage';
import { DevicesPage } from './features/devices/DevicesPage';
import { PairPage } from './features/devices/PairPage';
import { SessionsPage } from './features/sessions/SessionsPage';
import { NewSessionPage } from './features/sessions/start/NewSessionPage';
import { ChatPage } from './features/chat/ChatPage';
import { fetchMarkdownAhead } from './features/chat/markdownRenderer';
import { SettingsPage } from './features/settings/SettingsPage';
import { UsersPage } from './features/users/UsersPage';
import { ConnectPage } from './features/connect/ConnectPage';
import { CONNECT_PATH } from './features/connect/connectPath';
import { CallCorner } from './features/live/CallCorner';
import { useLiveHost } from './features/live/useLiveHost';
import { usePageTop } from './lib/usePageTop';
import { useAppBadge } from './push/useAppBadge';
import { useServiceWorkerNavigation } from './push/useServiceWorkerNavigation';
import { useAuth } from './stores/auth';
import { useConnectedAppsLoad } from './stores/connectedApps';
import { useConnection } from './stores/connection';
import { signOut } from './stores/signOut';
import { readSettingsFor, useSettings } from './stores/settings';

/**
 * A38: xterm.js is a third of a megabyte, and most opens of this app never
 * reach a terminal. The page is fetched when a device row is tapped, so the
 * boot bundle is the one it was before the emulator arrived.
 */
const TerminalPage = lazy(() =>
  import('./features/devices/TerminalPage').then((m) => ({ default: m.TerminalPage })),
);

/**
 * A page fetched when its route opens: the boot canvas while it arrives, and
 * the same canvas if it never does — the page-wide notice says why
 * (`stores/staleBuild.ts`).
 */
function LazyPage({ children }: { children: ReactNode }) {
  return (
    <ChunkBoundary loading={<div className="boot" aria-busy="true" />} failed={<div className="boot" />}>
      {children}
    </ChunkBoundary>
  );
}

export function App() {
  const status = useAuth((s) => s.status);
  const username = useAuth((s) => s.username);
  const check = useAuth((s) => s.check);
  const markSignedOut = useAuth((s) => s.markSignedOut);
  const connect = useConnection((s) => s.connect);
  const navigate = useNavigate();
  const location = useLocation();
  const language = useSettings((s) => s.language);

  useServiceWorkerNavigation();
  useAppBadge();
  // Every page shares the document's scroll, so a different one opens at its top.
  usePageTop();
  // The experimental voice assistant's call belongs to the page, not to a screen.
  useLiveHost();

  useConnectedAppsLoad(status === 'signed-in' ? username : null);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  useEffect(() => {
    void check();
  }, [check]);

  // A24: what this app remembers is the signed-in account's, not the browser's,
  // so two people who share one browser keep their own choices. It is read
  // before the browser paints the commit that changed the account, so the first
  // frame an account is drawn in already has its own settings rather than the
  // previous ones or the defaults.
  useLayoutEffect(() => {
    readSettingsFor(username);
  }, [username]);

  // A revoked session and the Sign out button end the same way: the socket is
  // closed and every store the account wrote to is emptied.
  const onUnauthorized = useCallback(() => {
    markSignedOut();
    signOut();
  }, [markSignedOut]);

  useEffect(() => {
    if (status === 'signed-in') connect(onUnauthorized);
    if (status === 'signed-out') signOut();
    if (status === 'handover') {
      // Emptied as on signing out, but whoever signed in stays so: the gateway says who that is.
      signOut();
      void check();
    }
  }, [status, connect, check, onUnauthorized]);

  // What draws the replies is fetched beside the connection, so that it is here
  // when the first of them is.
  useEffect(() => {
    if (status === 'signed-in') void fetchMarkdownAhead();
  }, [status]);

  useEffect(() => {
    if (status === 'signed-out' && location.pathname !== '/login') {
      // The hash carries the claim token of a `/pair` link (A23), so the
      // destination the login page returns to has to keep it.
      const from = `${location.pathname}${location.search}${location.hash}`;
      navigate('/login', { replace: true, state: { from } });
    }
  }, [status, location.pathname, location.search, location.hash, navigate]);

  return (
    <>
      {/* A microphone that is open is on show on every page, and can be closed there. */}
      <CallCorner key={language} />
      <Screens />
    </>
  );
}

/** What is on screen at this address, for whoever is signed in or for nobody. */
function Screens() {
  const status = useAuth((s) => s.status);
  // Every screen reads `strings`, which is a view on the table this names. The
  // routes carry it as their key so the words change on every open screen at
  // once, while the socket and the session probe of `App` stay untouched.
  const language = useSettings((s) => s.language);

  if (status === 'handover') return <Handover />;
  if (status === 'unknown') return <div className="boot" aria-busy="true" />;

  // Signed out, every path is the login screen. Rendering the requested page
  // first and redirecting from an effect would mount it for one pass, and its
  // mount effects would fire authenticated requests that can only 401.
  if (status === 'signed-out') {
    return (
      <Routes key={language}>
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }

  return (
    <Routes key={language}>
      <Route path="/login" element={<LoginPage />} />
      {/* A71: an app asking to connect to the account. */}
      <Route path={CONNECT_PATH} element={<ConnectPage />} />
      <Route path="/sessions/new" element={<NewSessionPage />} />
      <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
      {/* A38: a shell on one device, full screen — the emulator wants the page. */}
      <Route
        path="/devices/:deviceId/terminal"
        element={
          <LazyPage>
            <TerminalPage />
          </LazyPage>
        }
      />
      <Route element={<AppLayout />}>
        <Route path="/devices" element={<DevicesPage />} />
        {/* A33: one device, its agents, how each is signed in and its quota. */}
        <Route path="/devices/:deviceId" element={<DevicePage />} />
        <Route path="/pair" element={<PairPage />} />
        <Route path="/sessions" element={<SessionsPage />} />
        {/* General, Voice, Connected apps and Account, each at
            `/settings/<section>` (`features/settings/SettingsPage.tsx`). */}
        <Route path="/settings/*" element={<SettingsPage />} />
        <Route path="/users" element={<UsersPage />} />
      </Route>
      <Route path="/" element={<Landing />} />
      <Route path="*" element={<Landing />} />
    </Routes>
  );
}
