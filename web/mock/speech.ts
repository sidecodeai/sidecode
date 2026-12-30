/**
 * The mock's `WS /ws/stt`: a recogniser that hears a script, whatever is said
 * to it. A44: the provider detects the language, so nothing reads the
 * `language` an older app still sends, as the gateway ignores it. A57: a socket
 * that asked for no partials gets the final alone, for its `stt.stop`.
 *
 * The script is said once in a dictation. One that goes on for longer than a
 * segment takes another socket, which is there before the one it replaces is
 * told to stop (`useVoice.ts`), and that one hears silence: with the script
 * again, the field would hold the sentence twice.
 */
import type { RawData, WebSocket } from 'ws';

/** What the recogniser hears while the microphone is open, and at Done. */
export interface Speech {
  partials: string[];
  final: string;
}

/** How far apart the partials come. */
const PARTIAL_EVERY_MS = 2_000;

export const speech: Speech = {
  partials: [
    'also add a retry',
    'also add a retry to the token refresh path',
    'also add a retry to the token refresh path and re-run the suite',
  ],
  // A29: spoken the way speech arrives — a filler and two stammers — so what
  // the polish model does to it can be seen in the composer.
  final: 'um so also add a retry to the the token refresh path and re-run the suite on on the CI runner too',
};

const SILENCE: Speech = { partials: [], final: '' };

/** The sockets that still take audio, each with the person who speaks into it. */
const listening = new Map<SpeechSocket, string>();

export type SpeechSocket = Pick<WebSocket, 'send' | 'close' | 'on'>;

interface Utterance {
  /** Whose dictation it is. */
  username: string;
  partials: boolean;
  script: Speech;
}

export function transcribe(socket: SpeechSocket, { username, partials, script }: Utterance): void {
  const goesOn = [...listening.values()].includes(username);
  const heard = goesOn ? SILENCE : script;
  listening.set(socket, username);

  let told = 0;
  let hasAudio = false;
  const telling = setInterval(() => {
    const text = heard.partials[Math.min(told, heard.partials.length - 1)];
    if (!hasAudio || !partials || text === undefined) return;
    told += 1;
    socket.send(JSON.stringify({ type: 'stt.partial', text }));
  }, PARTIAL_EVERY_MS);
  const end = (): void => {
    clearInterval(telling);
    listening.delete(socket);
  };

  socket.on('message', (raw: RawData, isBinary: boolean) => {
    if (isBinary) {
      hasAudio = true;
      return;
    }
    const type = typeOf(raw);
    if (type !== 'stt.stop' && type !== 'stt.cancel') return;
    end();
    if (type === 'stt.cancel') return socket.close();
    socket.send(JSON.stringify({ type: 'stt.final', text: heard.final, language: 'en' }));
    setTimeout(() => socket.close(), 50);
  });
  socket.on('close', end);
}

function typeOf(raw: RawData): string | undefined {
  try {
    return (JSON.parse(String(raw)) as { type?: string }).type;
  } catch {
    return undefined;
  }
}
