import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AddDeviceModal } from '../src/features/devices/AddDeviceModal';
import { CommandLine } from '../src/features/devices/CommandLine';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { claudeAgent, codexAgent } from '../mock/fixtures';
import type { Device } from '../src/protocol/types';
import { strings } from '../src/strings';
import { linesEndInside } from './lineEnds';

const CODE = 'RC-7K42-QX9M';

/** A command on screen stands in parts, so it is known by the text of them all. */
const commandLike = (text: RegExp) => (_content: string, element: Element | null) =>
  element?.classList.contains('command-line') === true && text.test(element.textContent ?? '');

// Two one-liners are on screen now: this one, and the scan flow's (A23).
const PAIR_COMMAND = commandLike(/curl -fsSL.+--pair/);

const pairingResponse = {
  code: CODE,
  expires_at: Date.now() + 10 * 60_000,
  install: {
    macos: `curl -fsSL https://rc.example.com/install.sh | sh -s -- --pair ${CODE}`,
    // The gateway sends both keys and they hold the same string today. This one
    // differs so the test can see which key the modal reads now that nobody is
    // asked which platform they are on.
    linux: `curl -fsSL https://rc.example.com/install.sh | sh -s -- --pair-on-linux ${CODE}`,
  },
};

const pairedDevice: Device = {
  device_id: 'dev-new',
  name: 'new-laptop',
  platform: 'macos',
  hostname: 'new-laptop.local',
  arch: 'arm64',
  client_version: '0.1.0',
  online: true,
  last_seen: Date.now(),
  created_at: Date.now(),
  latency_ms: 24,
  agents: [claudeAgent, codexAgent],
};

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/devices/pairing') && init?.method === 'POST') {
        return new Response(JSON.stringify(pairingResponse), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }),
  );
  useConnection.setState({ pairing: null });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  useConnection.setState({ pairing: null });
  useAuth.setState({ config: null });
});

describe('AddDeviceModal', () => {
  it('renders nothing until it is opened', () => {
    const { container } = render(<AddDeviceModal open={false} onClose={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('requests a pairing code and shows the one-liner with the code', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    // The code appears twice: inside the one-liner and on its own below it.
    expect(await screen.findAllByText(new RegExp(CODE))).toHaveLength(2);
    expect(screen.getByText(PAIR_COMMAND)).toHaveTextContent(CODE);
    expect(screen.getByText(/single use/)).toHaveTextContent(/expires in \d+:\d\d/);
  });

  it('gives the command the whole width of its block, and Copy the end of the line under it', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    const command = await screen.findByText(PAIR_COMMAND);
    const under = command.nextElementSibling as HTMLElement;

    expect(command.parentElement).toHaveClass('pair-command');
    expect(under).toHaveTextContent(CODE);
    expect(under.lastElementChild).toBe(within(under).getByRole('button', { name: 'Copy' }));
  });

  it('says under its first paragraph where messages go, naming no agent vendor (A65)', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);

    const intro = await screen.findByText(strings.pairing.intro);
    const note = screen.getByText(strings.pairing.aiNote);
    expect(intro.nextElementSibling).toBe(note);
    expect(note).not.toHaveTextContent(/Anthropic|OpenAI/);
  });

  it('asks nobody which platform they are on and shows the one command', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);

    expect(screen.queryByRole('button', { name: 'macOS' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Linux' })).toBeNull();
    expect(screen.getByText(PAIR_COMMAND)).toHaveTextContent(pairingResponse.install.macos);
  });

  it('walks the live steps from pairing.progress and only then enables Continue', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);

    const stepItem = (label: string): HTMLElement => {
      const node = screen.getByText(label).closest('li');
      if (!node) throw new Error(`no step row for ${label}`);
      return node;
    };

    expect(stepItem('Gateway ready')).toHaveClass('done');
    expect(stepItem('Device handshake')).toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled();
    expect(screen.getByText('Waiting for this device')).toBeInTheDocument();

    useConnection.setState({ pairing: { code: CODE, step: 'enrolled' } });
    await waitFor(() => expect(stepItem('Device handshake')).toHaveClass('done'));
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled();

    useConnection.setState({ pairing: { code: CODE, step: 'online', device: pairedDevice } });
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Continue' })).toBeEnabled(),
    );
    expect(screen.getByText('new-laptop connected')).toBeInTheDocument();

    useConnection.setState({ pairing: { code: CODE, step: 'agents', device: pairedDevice } });
    await waitFor(() => expect(stepItem('Detect installed agents')).toHaveClass('done'));
    // Each a fact of its own: a line they wrap onto does not begin with the dot between two.
    const agents = document.querySelectorAll('.pair-agents.facts > span');
    expect([...agents].map((agent) => agent.textContent)).toEqual(['claude', 'codex']);
  });

  it('ignores progress frames for a different pairing code', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);
    useConnection.setState({ pairing: { code: 'RC-0000-0000', step: 'online', device: pairedDevice } });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled());
  });

  it('offers the scan flow beside the code, with its own one-liner (A23)', async () => {
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);

    expect(screen.getByRole('heading', { name: 'From your phone' })).toBeInTheDocument();
    // The scan one-liner carries no code: the host asks for its own token.
    const scan = screen.getByText(commandLike(/install\.sh \| sh$/));
    expect(scan.textContent).toBe(`curl -fsSL ${window.location.origin}/install.sh | sh`);
    expect(scan.textContent).not.toContain(CODE);
    expect(screen.getByText(/The host prints a QR code/)).toBeInTheDocument();
  });

  it('reveals the manual install steps on demand', async () => {
    const user = userEvent.setup();
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);
    await user.click(screen.getByRole('button', { name: 'Manual install' }));
    expect(screen.getByText(commandLike(/^rc-client pair --gateway/))).toHaveTextContent(CODE);
  });

  it('keeps an option of a manual step in one piece', async () => {
    linesEndInside('--user');
    const user = userEvent.setup();
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await user.click(await screen.findByRole('button', { name: 'Manual install' }));
    const [install] = document.querySelectorAll('.pair-manual-steps > li');
    expect(install?.textContent).toBe(strings.pairing.manualSteps[0]);
    const whole = [...install!.querySelectorAll('.word-whole')].map((word) => word.textContent);
    expect(whole).toEqual(['--user', 'rc-client']);
  });

  it('names the gateway by its public address in the commands it writes itself', async () => {
    useAuth.setState({ config: { public_origin: 'https://gateway.example.com' } as never });
    const user = userEvent.setup();
    render(<AddDeviceModal open onClose={vi.fn()} />);
    await screen.findByText(PAIR_COMMAND);
    await user.click(screen.getByRole('button', { name: 'Manual install' }));

    expect(screen.getByText(commandLike(/install\.sh \| sh$/)).textContent).toBe(
      'curl -fsSL https://gateway.example.com/install.sh | sh',
    );
    expect(screen.getByText(commandLike(/^rc-client pair/)).textContent).toMatch(
      /^rc-client pair --gateway https:\/\/gateway\.example\.com /,
    );
  });

  /**
   * The dialog puts focus on the first control that is enabled when it opens,
   * which is the scan flow's Copy: the one-liner's own is disabled until a code
   * has arrived. Once it has, that Copy is what the person does next.
   */
  describe('focus', () => {
    const commandCopy = (): HTMLElement =>
      within(document.querySelector('.pair-command') as HTMLElement).getByRole('button', {
        name: 'Copy',
      });

    it('goes to the one-liner’s Copy when the code arrives, and not to Cancel', async () => {
      render(<AddDeviceModal open onClose={vi.fn()} />);
      await screen.findByText(PAIR_COMMAND);

      await waitFor(() => expect(commandCopy()).toHaveFocus());
      expect(screen.getByRole('button', { name: 'Cancel' })).not.toHaveFocus();
    });

    it('leaves it where the person put it when the handshake moves on', async () => {
      render(<AddDeviceModal open onClose={vi.fn()} />);
      await screen.findByText(PAIR_COMMAND);
      await waitFor(() => expect(commandCopy()).toHaveFocus());
      const cancel = screen.getByRole('button', { name: 'Cancel' });
      cancel.focus();

      act(() => {
        useConnection.setState({ pairing: { code: CODE, step: 'enrolled' } });
      });
      act(() => {
        useConnection.setState({ pairing: { code: CODE, step: 'online', device: pairedDevice } });
      });
      await waitFor(() => expect(screen.getByRole('button', { name: 'Continue' })).toBeEnabled());

      expect(cancel).toHaveFocus();
    });

    it('goes back to it when a new code replaces one that expired', async () => {
      const NEXT = 'RC-9ZZZ-AAAA';
      let issued = 0;
      vi.stubGlobal(
        'fetch',
        vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
          const url = String(input);
          if (url.endsWith('/api/devices/pairing') && init?.method === 'POST') {
            issued += 1;
            const code = issued === 1 ? CODE : NEXT;
            return new Response(
              JSON.stringify({
                code,
                // The first code runs out within a second, so the link to ask for another appears.
                expires_at: Date.now() + (issued === 1 ? 700 : 10 * 60_000),
                install: { macos: `curl -fsSL https://rc.example.com/install.sh | sh -s -- --pair ${code}`, linux: '' },
              }),
              { status: 200, headers: { 'Content-Type': 'application/json' } },
            );
          }
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        }),
      );
      const user = userEvent.setup();
      render(<AddDeviceModal open onClose={vi.fn()} />);
      await screen.findByText(PAIR_COMMAND);
      await waitFor(() => expect(commandCopy()).toHaveFocus());

      await user.click(await screen.findByRole('button', { name: 'New code' }, { timeout: 4000 }));
      // The code is on screen twice: inside the one-liner and on its own below it.
      await screen.findAllByText(new RegExp(NEXT), undefined, { timeout: 4000 });

      await waitFor(() => expect(commandCopy()).toHaveFocus());
    }, 10_000);
  });

  it('cancels a code that comes after the dialog was closed', async () => {
    const { unmount } = render(<AddDeviceModal open onClose={vi.fn()} />);
    unmount();
    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        `/api/devices/pairing/${CODE}`,
        expect.objectContaining({ method: 'DELETE' }),
      ),
    );
  });

  it('cancels an unclaimed code when the dialog is dismissed', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<AddDeviceModal open onClose={onClose} />);
    await screen.findByText(PAIR_COMMAND);

    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(onClose).toHaveBeenCalled();
    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        `/api/devices/pairing/${CODE}`,
        expect.objectContaining({ method: 'DELETE' }),
      ),
    );
  });
});

describe('a command on screen', () => {
  /** The parts a line keeps whole, once their text is seen to be the command to the letter. */
  function partsOf(command: string): (string | null)[] {
    const { container } = render(<CommandLine command={command} />);
    const line = container.querySelector('.command-line');
    expect(line?.textContent).toBe(command);
    return [...(line?.children ?? [])].map((part) => part.textContent);
  }

  it('breaks at its spaces and after the slashes of an address, and in no option or code', () => {
    expect(partsOf(pairingResponse.install.macos)).toEqual([
      'curl',
      '-fsSL',
      'https://',
      'rc.example.com/',
      'install.sh',
      '|',
      'sh',
      '-s',
      '--',
      '--pair',
      CODE,
    ]);
  });

  it('keeps the lines and the blanks it was written with', () => {
    expect(partsOf(`curl -fsSL https://rc.example.com/install.sh | sh \\\n  -s -- --pair ${CODE}`)).toContain('\\');
    expect(partsOf(' ')).toEqual([]);
  });

  it('is cut inside a part only where that part alone is wider than the line', () => {
    const css = readFileSync(join(process.cwd(), 'src/features/devices/devices.css'), 'utf8');
    expect(css).toMatch(/\.command-line \{\s*white-space: pre-wrap;/);
    expect(css).toMatch(
      /\.command-line > span \{\s*display: inline-block;\s*max-width: 100%;\s*overflow-wrap: anywhere;/,
    );
    expect(css).not.toMatch(/word-break/);
  });
});
