/**
 * The capsule in the middle of the conversation's header: the session's title, "Untitled session"
 * for one with none (`docs/DESIGN.md` § "Session lists"), the project and the branch under it, and
 * the agent's mark, whose ring says in words too what the agent is doing.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { ChatHeader } from '../src/features/chat/ChatHeader';
import { strings } from '../src/strings';
import { devices, sessions } from '../mock/fixtures';
import type { Device, Session } from '../src/protocol/types';

const mac = devices[0]!;
/** A session at rest. */
const named: Session = { ...sessions[0]!, state: 'idle', turn: null, activity: null };

const header = (session: Session, device: Device | null = mac) =>
  render(
    <MemoryRouter>
      <ChatHeader session={session} agent={null} device={device} todos={[]} />
    </MemoryRouter>,
  );

const heading = (): HTMLElement => screen.getByRole('heading', { level: 1 });

describe('the title', () => {
  it('names a session with an empty title', () => {
    header({ ...named, title: '' });

    expect(heading()).toHaveTextContent(strings.sessions.untitled);
  });

  it('names one whose title is only whitespace', () => {
    header({ ...named, title: '   ' });

    expect(heading()).toHaveTextContent(strings.sessions.untitled);
  });

  it('leaves a real title alone, and says all of it where the line cuts it', () => {
    header(named);

    expect(heading()).toHaveTextContent(named.title);
    expect(screen.getByTitle(named.title)).toHaveTextContent(named.title);
  });
});

describe('the line under the title', () => {
  const git = { branch: 'main', dirty: false, ahead: 0, behind: 0, worktree: false };
  const line = (): string | null | undefined => document.querySelector('.chat-title-place')?.textContent;

  it('is the folder the session is in and the branch', () => {
    header({ ...named, cwd: '/Users/me/dev/remote-control/gateway', git });

    expect(line()).toBe('gateway · main');
  });

  it('is the folder alone outside a repository, and where the branch has no name', () => {
    const outside = header({ ...named, cwd: '/srv/tools/', git: null });
    expect(line()).toBe('tools');
    outside.unmount();

    header({ ...named, cwd: '/srv/tools', git: { ...git, branch: '' } });
    expect(line()).toBe('tools');
  });

  it('is "~" for a session in the home folder', () => {
    header({ ...named, cwd: '/Users/me', git: null });

    expect(line()).toBe('~');
  });
});

describe("the agent's mark", () => {
  const mark = (): HTMLElement => screen.getByRole('img', { name: /^Claude Code/ });

  it.each([
    ['running', strings.bar.state.working],
    ['starting', strings.bar.state.working],
    ['needs_approval', strings.bar.state.waiting],
    ['needs_input', strings.bar.state.waiting],
    ['error', strings.bar.state.failed],
  ] as const)('says what the ring says while the session is %s', (state, word) => {
    header({ ...named, state });

    expect(mark()).toHaveAccessibleName(`Claude Code, ${word}`);
  });

  it('is the agent alone at rest', () => {
    header(named);

    expect(mark()).toHaveAccessibleName('Claude Code');
    expect(mark()).toHaveAttribute('data-ring', 'none');
  });

  it('has no ring, and is faded, while the computer is offline or gone', () => {
    for (const device of [{ ...mac, online: false }, null]) {
      const view = header({ ...named, state: 'running' }, device);

      expect(mark()).toHaveAccessibleName('Claude Code');
      expect(mark()).toHaveAttribute('data-faded');
      view.unmount();
    }
  });
});
