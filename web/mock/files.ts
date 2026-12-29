/**
 * The files of the mock computers: what `session.file` reads (A77). One goes by its name, whatever
 * folder an agent put before it.
 */
import type { FilePiece } from '../src/protocol/frames';

const PIECE_BYTES = 512 * 1024;
const WRITTEN = Date.UTC(2026, 8, 9, 9, 0, 28);

/** Bars that go down and turn green: how often the tests failed, run after run. */
const FLAKE_RATE_PNG =
  'iVBORw0KGgoAAAANSUhEUgAAAeAAAAEsBAMAAADp0H1pAAAAFVBMVEX29vj////i5Ok4Yp80qGCaoKosLC676ND0AAACs0lEQVR4' +
  '2u3dwXHaQBSAYakDNHJcQFKBowoyQwM+UIAv9F9C4mHAnggkjWxpd99+/1kHf7xFLEjgppEkSZIkSZIkKXVdiJZq2y5Mh3qmu3zK' +
  'bSzwoTLvvLgLV2UDnhtx11U24trAbUTwobIBT44YODi4jQk+AAMDBwV3QQMGBgYOCH4+f3tvWYPPG5Qz+HkL8BswcDLw+RznSWzC' +
  'wDWCq3sdrm+n9f0z9uYBGBgYGBgYGLhS8GlV5YJ/rAO/ApcCPp3irGkTBq7xLL1ObOMBDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAz8' +
  'r5+FZ8LAwMDAwMDAwMDAwMDAKcDDe/WA++HSSy3g4RowcAhwfwO/AAMDA6cGz59+Q4GXbKJCgZe8xAIDlwNeZAEGzg/86Mr6r5vl' +
  '9+PL74sOKuQOAEsaGBg4a3D/358dHTzaRwYH96M/HBi4aPAwejMIDAwMDAycO3jVhrtg8LoNd7ngldsxYOBcwStP5cDAwMDAwMDA' +
  'wJWAL9fRPywTF/cXHVTIHQCWNDAwMDBwUHCf7AFIA0741a0k4D7hIgcG3gA8JPz+JTAwMDAwMDAwMDAwMHDe4J0egFzAu/3oVi7g' +
  '3RY5MPAu4P0uTyS5A2Dv2wRMGBgYGBgYGBgYuDLwJrf6ZAze5g1jvuCNbgQBBk4F3ujDa2BgYOAdwcf36gE/HS/9qQV8vAZcDfi6' +
  'yD+t8plHpSTwTffBqw58HPHuHLQW3D9+yzrsc9DOSxo4OvjOZy53bkXZ8qA7G4+xbmZ38qWfW+7u3Wy06UHj0T2NcZMv1V/6LwCl' +
  'tHrCEQIGBgYGBgYGBgYGBgYGBv5UG9N7AAYGDgoOeppugOsFt5U9hWOOuAGOvaYnV3TEEU974414ZsDhxLPeaIu6WVBb1XwjTbmR' +
  'JEmSJEmSJCl1fwENiu2pm3m6TAAAAABJRU5ErkJggg==';

const TEXTS: Readonly<Record<string, string>> = {
  'session.py': `"""Sessions and their refresh."""

from __future__ import annotations

import threading
from collections.abc import Callable
from time import monotonic

from auth.tokens import Token, TokenExpired


class Sessions:
    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()

    def refresh(self, token: Token) -> Token:
        with self._lock:
            if self._expired(token):
                raise TokenExpired(token)
            return self._rotate(token)

    def _expired(self, token: Token) -> bool:
        return token.expires_at <= self._clock()

    def _rotate(self, token: Token) -> Token:
        return Token.issue(token.account, now=self._clock())
`,
  'conftest.py': `import pytest

from tests.clocks import FrozenClock


@pytest.fixture
def frozen_clock() -> FrozenClock:
    return FrozenClock()
`,
  'AGENTS.md': `# Working in this repository

- **Layout:** \`gateway/\` is the server, \`client/\` runs on each computer, \`web/\` is the app.
- **Tests:** \`pytest -q\` in the first two, \`npm test\` in the last.

## Rules

1. Every change comes with a test.
2. Nothing is pushed to \`main\` without a review.
`,
  'pairing.md': `# Pairing a computer

1. Open **Computers** and choose *Add a computer*.
2. Run the command it shows on that computer.

| Step | What you see |
| --- | --- |
| Waiting | The code, for ten minutes |
| Paired | The computer in the list |
`,
};

/** A log of some megabytes, which an app reads on as the person comes to the end of what it has. */
const TEST_LOG = Array.from(
  { length: 60_000 },
  (_, at) => `[${String(at + 1).padStart(5, '0')}/60000] tests/test_refresh.py::test_refresh_flow PASSED\n`,
).join('');

type Refusal = { error: { code: string; message: string } };

/** A77: one piece of a file, or why there is none. `cwd` is the session's folder. */
export function filePiece(path: string, cwd: string, offset = 0): FilePiece | Refusal {
  const name = path.split('/').at(-1) ?? '';
  const about = { path: path.startsWith('/') ? path : `${cwd}/${path}`, modified: WRITTEN };
  const text = name === 'tests.log' ? TEST_LOG : TEXTS[name];
  if (name.endsWith('.zip')) return { ...about, size: 4_821_133, kind: 'other' };
  const picture = name === 'flake-rate.png';
  if (text === undefined && !picture) return { error: { code: 'not_found', message: `no such file: ${path}` } };
  const bytes = picture ? Buffer.from(FLAKE_RATE_PNG, 'base64') : Buffer.from(text ?? '');
  const end = Math.min(offset + PIECE_BYTES, bytes.length);
  return {
    ...about,
    size: bytes.length,
    ...(picture ? { kind: 'image', mime: 'image/png' } : { kind: 'text' }),
    data: bytes.subarray(offset, end).toString('base64'),
    next: end < bytes.length ? end : null,
  };
}
