import { devices } from '../mock/fixtures';
import type { Device } from '../src/protocol/types';

/** The fixtures' computers with a client from before A78, which takes files only inside a message. */
export const olderComputers: Device[] = devices.map((device) => ({ ...device, uploads: undefined }));
