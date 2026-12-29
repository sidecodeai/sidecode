/**
 * A25/A26/A64 — the five agents a device can report, and the shape the app must
 * still handle: an agent that lists nothing for a setting.
 * `docs/DESIGN.md` § "Agents": every agent is named, each is marked by its own
 * logo, and what an agent does not have is not drawn.
 */
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AgentLogo } from '../src/components/AgentLogo';
import { Composer } from '../src/features/chat/Composer';
import { StatusLine } from '../src/features/chat/StatusLine';
import { emptyTimeline } from '../src/stores/timeline';
import { agentLabel, strings } from '../src/strings';
import {
  antigravityAgent,
  antigravityHello,
  claudeAgent,
  devices,
  grokAgent,
  piAgent,
  sessions,
} from '../mock/fixtures';
import { composerField } from './composerField';
import { fixturesAvailable, readFixture } from './fixtures';
import type { AgentInfo, Session } from '../src/protocol/types';
import { labelled } from './choice';

vi.mock('../src/lib/gateway', () => ({
  rpc: vi.fn(async (method: string) => {
    throw new Error(`unexpected ${method}`);
  }),
}));

const sessionOf = (id: string): Session => {
  const found = sessions.find((s) => s.session_id === id);
  if (!found) throw new Error(`no such mock session ${id}`);
  return found;
};

/**
 * An agent no shipped device reports: nobody knows its id, it has no efforts
 * and no permission modes. `docs/DESIGN.md` § "Agents" — an absent control is
 * what an agent without that setting gets, and the mark falls back to a letter.
 */
const sparseAgent: AgentInfo = {
  agent: 'aider',
  available: true,
  version: '0.9.0',
  path: '/usr/local/bin/aider',
  models: [{ id: 'auto', label: 'Auto' }],
  default_model: 'auto',
  permission_modes: [],
  default_permission_mode: null,
  efforts: [],
  default_effort: null,
  capabilities: ['history'],
  attach: null,
  attach_ready: false,
  shared_interrupt: false,
  shared_settings: false,
  shared_attachments: false,
};

/** The logo the component drew, or the letter it fell back to. */
const logoOf = (agent: string): { tag: string; text: string } => {
  const { container } = render(<AgentLogo agent={agent} />);
  const el = container.querySelector('.agent-logo');
  if (!el) throw new Error(`no logo for ${agent}`);
  return { tag: el.tagName.toLowerCase(), text: el.textContent ?? '' };
};

describe('agent names and logos', () => {
  it('names every agent the device can report', () => {
    expect(agentLabel('claude')).toBe('Claude Code');
    expect(agentLabel('codex')).toBe('Codex');
    expect(agentLabel('grok')).toBe('Grok Build');
    expect(agentLabel('pi')).toBe('pi');
    expect(agentLabel('antigravity')).toBe('Antigravity');
  });

  it('draws each of them as its own logo', () => {
    for (const agent of ['claude', 'codex', 'grok', 'pi', 'antigravity']) {
      const logo = logoOf(agent);
      expect(logo.tag).toBe('svg');
      expect(logo.text).toBe('');
    }
  });

  it("draws Antigravity as Google's arch, in a square and in the ink as the others are (A64)", () => {
    const { container } = render(<AgentLogo agent="antigravity" />);
    const svg = container.querySelector('svg.agent-logo');
    const [, , width, height] = (svg?.getAttribute('viewBox') ?? '').split(' ').map(Number);
    expect(width).toBeGreaterThan(0);
    expect(width).toBe(height);
    const fills = [...(svg?.querySelectorAll('path') ?? [])].map((path) => path.getAttribute('fill'));
    expect(fills).toEqual(['currentColor']);
  });

  it('renders an agent nobody knows as itself, marked by its first letter', () => {
    expect(agentLabel('aider')).toBe('aider');
    expect(logoOf('aider')).toEqual({ tag: 'span', text: 'A' });
  });

  it('withdrew Cursor, which is now an id nobody knows (A26)', () => {
    expect(agentLabel('cursor')).toBe('cursor');
    expect(logoOf('cursor')).toEqual({ tag: 'span', text: 'C' });
  });

  it('names the working agent in the status line', () => {
    render(
      <StatusLine
        session={{ ...sessionOf('ses-pi'), state: 'running' }}
        deviceOnline
        timeline={emptyTimeline()}
      />,
    );
    expect(screen.getByText(strings.status.working('pi'))).toBeInTheDocument();
  });
});

describe.runIf(fixturesAvailable())('the mock advertises what the contract does', () => {
  it.each([
    ['grok', grokAgent],
    ['pi', piAgent],
    ['antigravity', antigravityAgent],
  ])('matches objects/agent.%s.json', (id, mocked) => {
    expect(mocked).toEqual(readFixture<AgentInfo>(`objects/agent.${id}.json`));
    // A27: each agent carries the capability the panel is drawn from.
    expect(mocked.capabilities).toContain('commands');
  });

  it('lists Antigravity in hello as the fixture without its account, which only device.agents carries (A64)', () => {
    const { accounts: _accounts, ...hello } = readFixture<AgentInfo>('objects/agent.antigravity.json');
    expect(antigravityHello).toEqual(hello);
    expect(devices.find((device) => device.device_id === 'dev-mac')?.agents).toContainEqual(hello);
  });
});

const renderComposer = (session: Session, agent: AgentInfo) =>
  render(
    <Composer
      session={session}
      agent={agent}
      deviceOnline
      queue={[]}
      sttEnabled={false}
      question={null}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSend={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );

describe('the composer draws what the agent has', () => {
  it('offers the permission picker on a pi session (A26)', () => {
    renderComposer(sessionOf('ses-pi'), piAgent);

    expect(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) })).toHaveTextContent(
      'Ask when needed',
    );
    expect(document.querySelector('.composer-word.readonly')).toBeNull();
    expect(screen.getByRole('button', { name: labelled(strings.composer.modelCard) })).toHaveTextContent(
      'Claude Sonnet 4.5 · High',
    );
  });

  it('reads the model alone for an agent with no efforts, and opens a card with no slider', async () => {
    renderComposer({ ...sessionOf('ses-pi'), agent: 'aider', model: 'auto', effort: null }, sparseAgent);

    const chip = screen.getByRole('button', { name: labelled(strings.composer.modelCard) });
    expect(chip).toHaveTextContent('Auto');
    expect(document.querySelector('.sized-box-shown [data-effort-word]')).toBeNull();

    await userEvent.click(chip);
    expect(screen.queryByRole('slider', { name: strings.composer.effort })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: labelled(strings.composer.permissionMode) }),
    ).not.toBeInTheDocument();
  });

  it('writes nothing on a terminal-held Grok session', () => {
    renderComposer(sessionOf('ses-grok-terminal'), grokAgent);

    expect(composerField()).toBeDisabled();
    // A25: Grok cannot be taken over, so the bar only says who holds it.
    expect(grokAgent.capabilities).not.toContain('takeover');
    expect(screen.queryByRole('button', { name: strings.compose.takeOver })).not.toBeInTheDocument();
  });
});

/**
 * `docs/DESIGN.md` § "The composer": a held session's field only says who holds
 * it, and Take over stands beside it where the agent can be taken over.
 */
describe('taking over is offered where the agent can be taken over', () => {
  const placeholderOf = () => composerField().getAttribute('placeholder');
  const takeOver = () => screen.queryByRole('button', { name: strings.compose.takeOver });

  it('says who holds it, and offers to take it over', () => {
    expect(claudeAgent.capabilities).toContain('takeover');
    renderComposer(sessionOf('ses-terminal'), claudeAgent);

    expect(placeholderOf()).toBe(strings.compose.terminal);
    expect(takeOver()).toBeInTheDocument();
  });

  it('says who holds it and offers nothing on one that cannot', () => {
    expect(grokAgent.capabilities).not.toContain('takeover');
    renderComposer(sessionOf('ses-grok-terminal'), grokAgent);

    expect(placeholderOf()).toBe(strings.compose.terminal);
    expect(takeOver()).not.toBeInTheDocument();
  });
});
