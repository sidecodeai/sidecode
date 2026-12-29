/** An agent's mark, its disc and its ring. jsdom paints nothing, so the look is read from the stylesheets. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { AgentDisc } from '../src/components/AgentDisc';
import { AgentLogo } from '../src/components/AgentLogo';
import { useConnection } from '../src/stores/connection';

const css = (name: string): string =>
  readFileSync(join(process.cwd(), 'src', 'components', name), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

/** The declarations of the one rule in the disc's stylesheet with this selector. */
const rule = (selector: string): string => {
  const [, body, more] = css('agentDisc.css').split(`\n${selector} {`);
  if (body === undefined || more !== undefined) throw new Error(`not one rule for ${selector}`);
  return body.slice(0, body.indexOf('}'));
};

const disc = (container: HTMLElement): HTMLElement => {
  const found = container.querySelector<HTMLElement>('.agent-disc');
  if (!found) throw new Error('no disc');
  return found;
};

describe('an agent on its disc', () => {
  it('is decoration until it is given words of its own', () => {
    const { container, rerender } = render(<AgentDisc agent="claude" ring="working" />);
    expect(disc(container)).toHaveAttribute('aria-hidden', 'true');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();

    rerender(<AgentDisc agent="claude" ring="working" label="Claude Code, working" />);
    expect(screen.getByRole('img', { name: 'Claude Code, working' })).toBe(disc(container));
  });

  it('has a ring only when there is something to say', () => {
    const { container, rerender } = render(<AgentDisc agent="codex" />);
    expect(container.querySelector('.agent-disc-ring')).toBeNull();
    for (const ring of ['working', 'waiting', 'failed'] as const) {
      rerender(<AgentDisc agent="codex" ring={ring} />);
      expect(disc(container)).toHaveAttribute('data-ring', ring);
      expect(container.querySelectorAll('.agent-disc-ring')).toHaveLength(1);
    }
  });

  it('stands on a disc of its own unless it is plain', () => {
    const { container, rerender } = render(<AgentDisc agent="codex" />);
    expect(container.querySelector('.agent-disc-body')).toHaveClass('glass-flat');
    rerender(<AgentDisc agent="codex" size="title" plain faded />);
    expect(container.querySelector('.agent-disc-body')).toBeNull();
    expect(disc(container)).toHaveAttribute('data-size', 'title');
    expect(disc(container)).toHaveAttribute('data-faded');
  });

  it("draws Claude's mark in its clay and marks an agent nobody knows by its letter", () => {
    const { container, rerender } = render(<AgentDisc agent="claude" />);
    expect(container.querySelector('.agent-logo')).toHaveClass('tinted');
    rerender(<AgentDisc agent="aider" />);
    expect(container.querySelector('.agent-logo')).toHaveTextContent('A');
  });

  it('turns the working arc by transform alone, and holds it still where motion is unwelcome', () => {
    const sheet = css('agentDisc.css');
    expect(sheet).toMatch(/animation: rc-spin 2s steps\(60\) infinite;/);
    expect(css('ui.css')).toMatch(/@keyframes rc-spin \{\s*to \{\s*transform: rotate\(360deg\);\s*\}\s*\}/);
    const reduced = sheet.slice(sheet.indexOf('@media (prefers-reduced-motion: reduce)'));
    expect(reduced).toMatch(/animation: none;/);
    expect(reduced).not.toMatch(/display: none/);
  });

  // Whatever moves over glass, or in the same frame as something across the window, has the glass blurred anew.
  it('stands still in a title, which is on glass: a whole circle, pale', () => {
    const working = ".agent-disc[data-ring='working']";
    expect(rule(`${working}[data-size='title'] > .agent-disc-ring`)).toMatch(/border: 2px solid color-mix\(/);
    const turning = [...css('agentDisc.css').matchAll(/^\s*(\.agent-disc\[data-ring='working'\]\S*) > /gm)]
      .map(([, selector]) => selector)
      .filter((selector) => !/\[data-(size='title'|still)\]$/.test(selector ?? ''));
    expect(new Set(turning)).toEqual(
      new Set([`${working}:not([data-size='title'])`, `${working}[data-size='line']`]),
    );
  });

  it('stands still while the connection is lost: nobody knows whether the agent goes on', () => {
    const { container } = render(<AgentDisc agent="claude" ring="working" />);
    expect(disc(container)).not.toHaveAttribute('data-still');

    act(() => useConnection.setState({ lostSince: 1 }));
    expect(disc(container)).toHaveAttribute('data-ring', 'working');
    expect(disc(container)).toHaveAttribute('data-still');
    const still = ".agent-disc[data-ring='working'][data-still] > .agent-disc-ring";
    expect(rule(still)).toMatch(/animation: none;/);
    // As strong as the rule that turns it, so it has to come after that one.
    const sheet = css('agentDisc.css');
    expect(sheet.indexOf(still)).toBeGreaterThan(sheet.indexOf('animation: rc-spin'));

    act(() => useConnection.setState({ lostSince: null }));
    expect(disc(container)).not.toHaveAttribute('data-still');
  });

  it('turns by the page’s clock, wherever it began, and in the transcript half a step after the rows', () => {
    const { container } = render(<AgentDisc agent="claude" ring="working" />);
    const ring = container.querySelector<HTMLElement>('.agent-disc-ring')!;
    const turn = { startTime: 812.4 };
    ring.getAnimations = () => [turn as unknown as Animation];

    // `animationstart` in a browser: jsdom has no AnimationEvent, and there React listens for the prefixed one.
    fireEvent(ring, new Event('webkitAnimationStart', { bubbles: true }));

    expect(turn.startTime).toBe(0);
    expect(rule(".agent-disc[data-ring='working'][data-size='line'] > .agent-disc-ring")).toMatch(
      /animation-delay: calc\(2s \/ 120\);/,
    );
  });
});

describe("the mark's box", () => {
  it('does not cut the mark, which reaches its edge', () => {
    expect(css('ui.css')).toMatch(/\n\.agent-logo \{[^}]*\boverflow: visible;/);
  });
});

describe("the mark's colour", () => {
  it("is the line's own unless it is asked for", () => {
    const { container } = render(<AgentLogo agent="claude" />);
    expect(container.querySelector('.agent-logo')).not.toHaveClass('tinted');
    expect(css('ui.css')).toMatch(/\.agent-logo\.tinted\[data-agent='claude'\] \{\s*color: var\(--clay\);\s*\}/);
  });
});
