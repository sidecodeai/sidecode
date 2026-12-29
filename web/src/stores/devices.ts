import { create } from 'zustand';
import { api } from '../lib/api';
import { errorText, saysNoConnection } from '../lib/errors';
import { rpc } from '../lib/gateway';
import { RequestError } from '../lib/ws';
import { strings } from '../strings';
import type { Device } from '../protocol/types';

interface DevicesState {
  devices: Device[];
  /** Whether the list has come, from a request or the socket. One that failed brought none. */
  loaded: boolean;
  error: string | null;
  /**
   * A22: why a `device.update` was refused outright, per device. The gateway
   * only records `update_state: "failed"` for an update it accepted, so a
   * refusal of a retry (a running session, a client installed from source)
   * lives here until the gateway sends that device again. That there was no
   * connection to send one over lives here only until there is.
   */
  updateErrors: Record<string, string>;
  load: () => Promise<void>;
  replaceAll: (devices: Device[]) => void;
  upsert: (device: Device) => void;
  remove: (deviceId: string) => void;
  rename: (deviceId: string, name: string) => Promise<void>;
  revoke: (deviceId: string) => Promise<void>;
  requestUpdate: (deviceId: string, build: string) => Promise<void>;
  /** The app is connected, so no retry fails for want of a connection any more. */
  forgetNoConnection: () => void;
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

const without = (errors: Record<string, string>, deviceId: string): Record<string, string> => {
  if (!(deviceId in errors)) return errors;
  const next = { ...errors };
  delete next[deviceId];
  return next;
};

const byName = (a: Device, b: Device): number => a.name.localeCompare(b.name);

/** The computers that are back: offline in one list, online in the next. */
export const backOnline = (before: readonly Device[], now: readonly Device[]): string[] =>
  now
    .filter(({ device_id: id, online }) => online && before.some((d) => d.device_id === id && !d.online))
    .map(({ device_id: id }) => id);

export const useDevices = create<DevicesState>((set, get) => ({
  devices: [],
  loaded: false,
  error: null,
  updateErrors: {},

  load: async () => {
    try {
      const { devices } = await api.devices();
      set({ devices: [...devices].sort(byName), loaded: true, error: null });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : 'failed' });
      throw err;
    }
  },

  replaceAll: (devices) => set({ devices: [...devices].sort(byName), loaded: true }),

  upsert: (device) =>
    set((s) => {
      const next = s.devices.filter((d) => d.device_id !== device.device_id);
      next.push(device);
      // The gateway's own `update_state` now speaks for this device.
      return { devices: next.sort(byName), updateErrors: without(s.updateErrors, device.device_id) };
    }),

  remove: (deviceId) =>
    set((s) => ({ devices: s.devices.filter((d) => d.device_id !== deviceId) })),

  rename: async (deviceId, name) => {
    const { device } = await api.renameDevice(deviceId, name);
    get().upsert(device);
  },

  revoke: async (deviceId) => {
    await api.removeDevice(deviceId);
    get().remove(deviceId);
  },

  requestUpdate: async (deviceId, build) => {
    set((s) => ({ updateErrors: without(s.updateErrors, deviceId) }));
    try {
      await rpc('device.update', { device_id: deviceId, build });
    } catch (err) {
      // The device's own words — a running session, an unsupported install. A request that
      // never got there has none, and without any the row would drop its line and the retry.
      const message = err instanceof RequestError ? err.message || errorText(err) : strings.errors.generic;
      set((s) => ({ updateErrors: { ...s.updateErrors, [deviceId]: message } }));
    }
  },

  forgetNoConnection: () => {
    for (const [deviceId, reason] of Object.entries(get().updateErrors)) {
      if (saysNoConnection(reason)) set((s) => ({ updateErrors: without(s.updateErrors, deviceId) }));
    }
  },

  reset: () => set({ devices: [], loaded: false, error: null, updateErrors: {} }),
}));

/** Why an update failed, when it is the gateway that gave up waiting (`UPDATE_TIMEOUT_MESSAGE`). */
const GAVE_UP = 'the device did not come back';

/** The gateway words one reason itself, which is said in the reader's language. Any other is the device's. */
const reasonWords = (message: string): string =>
  message === GAVE_UP ? strings.devices.didNotComeBack : message;

/**
 * A36: the third line of a device row, or null when there is nothing to say —
 * which is the ordinary case, because the gateway brings every device to the
 * wheel it serves on its own. A device only speaks while its update runs and
 * once it has failed; the version it runs is nobody's to watch.
 */
export const updateNotice = (
  device: Device,
  localError: string | undefined,
): { tone: 'updating' | 'failed'; text: string } | null => {
  if (device.update_state === 'updating') return { tone: 'updating', text: strings.devices.updating };
  const failure = localError ?? (device.update_state === 'failed' ? device.update_message : null);
  if (failure) return { tone: 'failed', text: strings.devices.updateFailed(reasonWords(failure)) };
  return null;
};

/** A78: whether a computer takes a file of any size, or undefined while it is not known which one it is. */
export const takesAnyFile = (deviceId: string | undefined) => (s: DevicesState): boolean | undefined => {
  const device = selectDevice(deviceId)(s);
  return device && device.uploads === true;
};

export const selectDevice = (deviceId: string | undefined) => (s: DevicesState): Device | undefined =>
  deviceId ? s.devices.find((d) => d.device_id === deviceId) : undefined;
