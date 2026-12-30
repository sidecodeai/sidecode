/** Thin fetch wrapper for the gateway HTTP API (PROTOCOL-FROZEN.md §2). */
import type {
  BoardInfo,
  Device,
  PolishInfo,
  PolishModelsResponse,
  PolishRequest,
  PolishResponse,
  Preferences,
  Session,
  SuggestionsInfo,
  User,
  UserRecord,
  UserRole,
  UserState,
  WireError,
} from '../protocol/types';

export type { User, UserRole };

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, error: WireError) {
    super(error.message);
    this.name = 'ApiError';
    this.status = status;
    this.code = error.code;
  }
}

export const isUnauthorized = (e: unknown): boolean =>
  e instanceof ApiError && (e.status === 401 || e.code === 'unauthorized');

async function parseError(res: Response): Promise<WireError> {
  try {
    const body = (await res.json()) as { error?: WireError };
    if (body?.error?.code) return body.error;
  } catch {
    /* not JSON */
  }
  return { code: String(res.status), message: res.statusText || 'Request failed' };
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  headers.set('Accept', 'application/json');
  const res = await fetch(path, { ...init, headers, credentials: 'same-origin' });
  if (!res.ok) throw new ApiError(res.status, await parseError(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const get = <T>(path: string) => request<T>(path);
const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });
const patch = <T>(path: string, body: unknown) =>
  request<T>(path, { method: 'PATCH', body: JSON.stringify(body) });
const del = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'DELETE', body: body === undefined ? undefined : JSON.stringify(body) });

export interface HealthResponse {
  ok: boolean;
  version: string;
  protocol: number;
  /** A24: `registration_open` says whether `POST /api/register` takes accounts. */
  auth: { mode: string; registration_open: boolean };
}


/** A22: the client wheel the gateway serves. Absent in a developer checkout. */
export interface ClientBuildInfo {
  /** The version an update installs. A gateway too old to say leaves it out. */
  version?: string;
  build: string;
  url: string;
}

export interface ConfigResponse {
  public_origin: string;
  /**
   * A44: `languages` is always `["auto"]`; the gateway's provider detects the
   * language. A57: `streaming` says whether its words arrive while the audio
   * does; a gateway too old to say leaves it out, which is live.
   */
  stt: {
    enabled: boolean;
    languages: string[];
    streaming?: boolean;
    /** The provider that receives the dictated audio, for the apps' permission; absent when none is named. */
    provider_name?: string;
  };
  /** A29: absent from a gateway too old to polish dictation, which is "off". */
  polish?: PolishInfo;
  /** A62: absent from a gateway too old to keep task boards, which offers none. */
  board?: BoardInfo;
  /** A83: absent from a gateway too old to suggest replies, which offers none. */
  suggestions?: SuggestionsInfo;
  push: { web_enabled: boolean; apns_enabled: boolean };
  version: string;
  client?: ClientBuildInfo;
}

export interface SessionResponse {
  ok: boolean;
  user: User;
  exp: number;
}

export interface LoginResponse {
  ok: boolean;
  token: string;
  exp: number;
  user: User;
}

/** A24: `GET /api/users`, the admin's list. */
export interface UserListResponse {
  users: UserRecord[];
  registration_open: boolean;
}

export interface UserPatch {
  state?: UserState;
  role?: UserRole;
  password?: string;
}

export interface PairingResponse {
  code: string;
  expires_at: number;
  install: { macos: string; linux: string };
}

/** A23: what claiming a host's scan token hands back — an ordinary pairing code. */
export interface PairingClaimResponse {
  code: string;
  expires_at: number;
}

/** A35: `GET` and `PATCH /api/preferences`, the caller's account only. */
export interface PreferencesResponse {
  preferences: Preferences;
}

/**
 * A35, A41: every field is optional and the ones present are set, so one
 * request carries one changed switch or the whole of what an app has to say.
 */
export type PreferencesPatch = Partial<Preferences>;

/** A71: the app asking to connect, as the connection page names it. */
export interface ConnectClient {
  name: string;
  /** The host of its published address, or of its first return address when it has none. */
  host: string;
  /** Whether the gateway read the app's published address, rather than a registration anyone can make. */
  verified: boolean;
}

/**
 * A71: what `GET /api/connect/request` answers once the return address is
 * trusted: a request to ask about, or where to send the browser back with the
 * reason the request was refused.
 */
export type ConnectRequestAnswer =
  | { redirect: string }
  | { request: string; client: ConnectClient; account: string };

/**
 * A71: one app connected to the account, as Settings lists it: one that
 * connected through `/connect` (`oauth`), or an access token the person
 * created for an assistant that takes a key (`token`), which has
 * no host, is never verified and expires.
 */
export interface ConnectedApp {
  id: string;
  kind: 'oauth' | 'token';
  name: string;
  host: string | null;
  verified: boolean;
  created_at: number;
  /** Null for an app that has not used the connection yet. */
  last_used_at: number | null;
  /** When an access token stops working; null for an app that connected through `/connect`. */
  expires_at: number | null;
}

/** A71: a new access token, the one time the gateway hands it out. */
export interface CreatedToken {
  id: string;
  name: string;
  token: string;
  expires_at: number;
  created_at: number;
}

export const api = {
  health: () => get<HealthResponse>('/api/health'),
  config: () => get<ConfigResponse>('/api/config'),
  session: () => get<SessionResponse>('/api/session'),
  login: (username: string, password: string) =>
    post<LoginResponse>('/api/login', { username, password }),
  register: (username: string, password: string) =>
    post<LoginResponse>('/api/register', { username, password }),
  changePassword: (currentPassword: string, newPassword: string) =>
    post<{ ok: boolean }>('/api/password', {
      current_password: currentPassword,
      new_password: newPassword,
    }),
  logout: () => post<{ ok: boolean }>('/api/logout'),

  users: () => get<UserListResponse>('/api/users'),
  createUser: (username: string, password: string, role: UserRole) =>
    post<{ user: UserRecord }>('/api/users', { username, password, role }),
  patchUser: (username: string, body: UserPatch) =>
    patch<{ user: UserRecord }>(`/api/users/${encodeURIComponent(username)}`, body),
  deleteUser: (username: string) =>
    del<{ ok: boolean }>(`/api/users/${encodeURIComponent(username)}`),
  setRegistration: (open: boolean) => patch<{ open: boolean }>('/api/registration', { open }),

  devices: () => get<{ devices: Device[] }>('/api/devices'),
  renameDevice: (deviceId: string, name: string) =>
    patch<{ device: Device }>(`/api/devices/${encodeURIComponent(deviceId)}`, { name }),
  removeDevice: (deviceId: string) =>
    del<{ ok: boolean }>(`/api/devices/${encodeURIComponent(deviceId)}`),

  createPairing: () => post<PairingResponse>('/api/devices/pairing'),
  cancelPairing: (code: string) =>
    del<{ ok: boolean }>(`/api/devices/pairing/${encodeURIComponent(code)}`),
  claimPairingRequest: (token: string) =>
    post<PairingClaimResponse>(`/api/pairing/requests/${encodeURIComponent(token)}/claim`),

  sessions: (params?: { device_id?: string; archived?: boolean }) => {
    const q = new URLSearchParams();
    if (params?.device_id) q.set('device_id', params.device_id);
    if (params?.archived !== undefined) q.set('archived', String(params.archived));
    const qs = q.toString();
    return get<{ sessions: Session[] }>(`/api/sessions${qs ? `?${qs}` : ''}`);
  },

  /** A35: the account's preferences, the same on every app and device. */
  preferences: () => get<PreferencesResponse>('/api/preferences'),
  setPreferences: (body: PreferencesPatch) =>
    patch<PreferencesResponse>('/api/preferences', body),

  /** A29: the models the operator's provider offers, for the Voice settings. */
  polishModels: () => get<PolishModelsResponse>('/api/polish/models'),
  /** A29: one dictation said cleanly. Nothing is stored and nothing is sent on. */
  polish: (body: PolishRequest, signal?: AbortSignal) =>
    request<PolishResponse>('/api/polish', {
      method: 'POST',
      body: JSON.stringify(body),
      ...(signal ? { signal } : {}),
    }),

  /** A71: the request an app sent the browser with, read under the signed-in account. */
  connectRequest: (search: string) => get<ConnectRequestAnswer>(`/api/connect/request${search}`),
  /** A71: Allow or Cancel; either way the answer is where the browser goes back to. */
  connectDecision: (request: string, allow: boolean) =>
    post<{ redirect: string }>('/api/connect/decision', { request, allow }),
  connectedApps: () => get<{ apps: ConnectedApp[] }>('/api/connected-apps'),
  disconnectApp: (id: string) => del<void>(`/api/connected-apps/${encodeURIComponent(id)}`),
  createAccessToken: (name: string) => post<CreatedToken>('/api/connected-apps/tokens', { name }),

  vapidKey: () => get<{ public_key: string }>('/api/push/web/vapid'),
  subscribePush: (subscription: unknown) =>
    post<{ ok: boolean }>('/api/push/web/subscribe', { subscription }),
  unsubscribePush: (endpoint: string) =>
    del<{ ok: boolean }>('/api/push/web/subscribe', { endpoint }),
};
