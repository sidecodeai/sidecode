/**
 * The Markdown renderer is a chunk of its own, fetched as soon as somebody is
 * signed in, so that the first reply is drawn with it at once instead of
 * standing there as its raw text (`src/features/chat/markdownRenderer.ts`).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { App } from '../src/App';
import { fetchMarkdownAhead } from '../src/features/chat/markdownRenderer';
import { MarkdownText } from '../src/features/chat/MarkdownText';
import { useAuth } from '../src/stores/auth';
import { strings } from '../src/strings';
import { json } from './json';

vi.unmock('../src/features/chat/markdownRenderer');

/** Called once in this file, when the chunk is first asked for. */
const asked = vi.hoisted(() => vi.fn());

vi.mock('../src/features/chat/Markdown', () => {
  asked();
  return { default: ({ text }: { text: string }) => text.replaceAll('**', '') };
});

class SilentSocket {
  close(): void {}
  send(): void {}
}

/** A gateway that knows nobody in this browser. */
async function gateway(input: RequestInfo | URL): Promise<Response> {
  const path = new URL(String(input), 'http://gateway.test').pathname;
  if (path === '/api/session') return json({ ok: false, error: { code: 'unauthorized' } }, 401);
  return json({});
}

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(gateway));
  vi.stubGlobal('WebSocket', SilentSocket);
  useAuth.setState({ status: 'unknown', username: null, config: null, version: null });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the Markdown renderer', () => {
  it('is fetched once somebody is signed in, before there is a reply, and not for a visitor', async () => {
    open('/');
    expect(await screen.findByText(strings.login.subtitle)).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(asked).not.toHaveBeenCalled();

    // The same page, which has no reply on it.
    act(() => useAuth.setState({ status: 'signed-in', username: 'alice' }));
    await waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
  });

  it('draws the first reply at once when it is here already', async () => {
    await fetchMarkdownAhead();
    render(<MarkdownText text="a **bold** answer" />);
    expect(screen.getByText('a bold answer')).toBeInTheDocument();
    expect(screen.queryByText('a **bold** answer')).toBeNull();
  });
});
