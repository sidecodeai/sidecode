/**
 * Owns the app socket lifecycle and fans incoming push frames out to the
 * device / session / chat stores.
 */
import { create } from 'zustand';
import { saysNoConnection, saysOffline } from '../lib/errors';
import { getSocket, setSocket } from '../lib/gateway';
import { watchAway } from '../lib/watchAway';
import { AppSocket, socketUrl, type SocketStatus } from '../lib/ws';
import type { PairingStep, PushFrame } from '../protocol/frames';
import type { BoardInfo, Device, PolishInfo, SuggestionsInfo } from '../protocol/types';
import { useAuth } from './auth';
import { useBoards } from './board';
import { useChat } from './chat';
import { backOnline, useDevices } from './devices';
import { useDrafts } from './drafts';
import { usePreferences } from './preferences';
import { sessionKey, useSessions } from './sessions';
import { NEW_SESSION, useStart } from './start';
import { pushTerminalFrame } from './terminal';

export interface PairingProgress {
  code: string;
  step: PairingStep;
  device?: Device;
}

interface ConnectionState {
  status: SocketStatus;
  /**
   * When the app gave the connection up for lost, by this clock, or null. From
   * then on a page says so, and nobody knows any more whether an agent that was
   * last heard of at work is still at it, so what shows that stands still.
   */
  lostSince: number | null;
  helloAt: number | null;
  gatewayVersion: string | null;
  protocol: number | null;
  username: string | null;
  /**
   * Whether this gateway transcribes, and (A57) whether its words arrive while
   * the audio does — absent from a gateway too old to say. Its language list is
   * nothing to choose from since A44 — the provider detects the language — so
   * it is not kept. A65: the provider the audio goes to, for the permission,
   * like `polish`, `board` and `suggestions`, which keep theirs in the objects
   * themselves.
   */
  stt: { enabled: boolean; streaming?: boolean; provider_name?: string };
  /** A29: whether this gateway can polish a dictation. Off until `hello` says so. */
  polish: PolishInfo;
  /**
   * A62: whether this gateway keeps task boards, or null until a `hello` says
   * and on a gateway too old to say, where no board is offered anywhere.
   */
  board: BoardInfo | null;
  /** A83: whether this gateway suggests replies, or null as for `board`. */
  suggestions: SuggestionsInfo | null;
  /** server_time minus the local clock at the last hello, in milliseconds. */
  clockSkewMs: number;
  pairing: PairingProgress | null;
  onUnauthorized: (() => void) | null;
  connect: (onUnauthorized: () => void) => void;
  disconnect: () => void;
  clearPairing: () => void;
}

/**
 * What the store knows before a `hello`. Sign-out puts it back here, so the
 * composer never offers a capability the next `hello` has not confirmed and
 * nothing of the previous account is left to read.
 */
type Disconnected = Omit<
  ConnectionState,
  'connect' | 'disconnect' | 'clearPairing' | 'onUnauthorized'
>;

function disconnected(): Disconnected {
  return {
    status: 'closed',
    lostSince: null,
    helloAt: null,
    gatewayVersion: null,
    protocol: null,
    username: null,
    stt: { enabled: false },
    polish: { enabled: false },
    board: null,
    suggestions: null,
    clockSkewMs: 0,
    pairing: null,
  };
}

let endWatch: (() => void) | null = null;

/**
 * The watch begins with the first moment without a connection, goes on through
 * every try to make one, and ends with a connection or a sign-out.
 */
function followSocket(status: SocketStatus, set: Setter): void {
  if (status === 'connecting' || status === 'reconnecting') {
    endWatch ??= watchAway((lostSince) => set({ lostSince }));
    set({ status });
    return;
  }
  endWatch?.();
  endWatch = null;
  set({ status, lostSince: null });
  if (status === 'open') forgetNoConnection();
}

/** What a store keeps as refused for want of a connection. A page forgets what it says itself. */
function forgetNoConnection(): void {
  useDevices.getState().forgetNoConnection();
  useDrafts.getState().forgetRefusals(saysNoConnection);
}

/** Whether a draft is for this computer: its session is there, or the new one is to be. */
const isFor = (key: string, deviceId: string): boolean =>
  key === NEW_SESSION
    ? useStart.getState().choices.deviceId === deviceId
    : key.startsWith(sessionKey(deviceId, ''));

/**
 * That a computer was offline is no longer why its drafts came back, or why anything else failed in
 * its conversations, once it is back itself.
 */
useDevices.subscribe(({ devices }, { devices: before }) => {
  const back = backOnline(before, devices);
  useDrafts
    .getState()
    .forgetRefusals((reason, key) => saysOffline(reason) && back.some((id) => isFor(key, id)));
});

export const useConnection = create<ConnectionState>((set, get) => ({
  ...disconnected(),
  status: 'idle',
  onUnauthorized: null,

  connect: (onUnauthorized) => {
    if (get().status !== 'idle' && get().status !== 'closed') return;
    const socket = new AppSocket({
      url: socketUrl('/ws/app'),
      onStatus: (status) => followSocket(status, set),
      onFrame: (frame) => handleFrame(frame, set),
      onUnauthorized,
    });
    setSocket(socket);
    set({ onUnauthorized });
    socket.start();
  },

  disconnect: () => {
    getSocket()?.stop();
    setSocket(null);
    set({ ...disconnected(), onUnauthorized: null });
  },

  clearPairing: () => set({ pairing: null }),
}));

type Setter = (partial: Partial<ConnectionState>) => void;

function handleFrame(frame: PushFrame, set: Setter): void {
  switch (frame.type) {
    case 'hello': {
      // The socket dials with the browser's cookie, and another tab may have signed somebody else in
      // meanwhile. Nothing of theirs goes in with what this tab holds of the last person's.
      if (useAuth.getState().handOverTo(frame.user.username)) return;
      useDevices.getState().replaceAll(frame.devices);
      useSessions.getState().replaceAll(frame.sessions);
      // A62: boards kept for another account go before this one's preferences land.
      useBoards.getState().forAccount(frame.user.username);
      // A35: the account's switches, or nothing at all on an older gateway.
      usePreferences.getState().fromHello(frame.preferences);
      set({
        helloAt: Date.now(),
        gatewayVersion: frame.gateway_version,
        protocol: frame.protocol,
        username: frame.user.username,
        stt: {
          enabled: frame.stt.enabled,
          streaming: frame.stt.streaming,
          provider_name: frame.stt.provider_name,
        },
        polish: frame.polish ?? { enabled: false },
        board: frame.board ?? null,
        suggestions: frame.suggestions ?? null,
        clockSkewMs:
          typeof frame.server_time === 'number' ? frame.server_time - Date.now() : 0,
      });
      return;
    }
    case 'device.updated':
      useDevices.getState().upsert(frame.device);
      return;
    case 'device.removed':
      useDevices.getState().remove(frame.device_id);
      return;
    case 'session.updated':
      useSessions.getState().upsert(frame.session);
      return;
    // A73: the line under one session's title, between two of its summaries.
    case 'session.activity':
      useSessions.getState().setActivity(frame.device_id, frame.session_id, frame.activity);
      return;
    case 'session.removed':
      useSessions.getState().remove(frame.device_id, frame.session_id);
      return;
    case 'session.event':
      // Amendment A5: `device_id` is present when the gateway stamped it.
      useChat.getState().ingestEvent(frame.session_id, frame.event, frame.device_id);
      return;
    case 'preferences.updated':
      usePreferences.getState().apply(frame.preferences);
      return;
    // A62: a board this socket watches changed; only its owner's watching sockets get it.
    case 'board.updated':
      useBoards.getState().apply(frame);
      return;
    // A38: bytes and the shell's end, for the one terminal page that asked.
    // The gateway sends them to this connection alone, so there is nobody to
    // fan them out to; the feed hands them straight to whoever is open.
    case 'terminal.output':
    case 'terminal.exited':
      pushTerminalFrame(frame);
      return;
    case 'pairing.progress':
      set({
        pairing: {
          code: frame.code,
          step: frame.step,
          ...(frame.device ? { device: frame.device } : {}),
        },
      });
      return;
    default:
      return;
  }
}

export const isOnline = (status: SocketStatus): boolean => status === 'open';
