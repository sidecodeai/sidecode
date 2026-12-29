/**
 * The dots the web draws: the connection's at the head of Settings, a device's
 * own, and the one over the steps of pairing a device, in the device's green
 * once it is there. A session has none: its state is the ring round its agent's
 * mark (`docs/DESIGN.md` § "The ring round the mark").
 *
 * This suite is their looks, so it reads `src/components/ui.css` — a component
 * test cannot see a stylesheet jsdom never loads — plus the class each one
 * renders, which is what ties the markup to those rules.
 * `tests/SettingsPage.test.tsx` holds which tone a connection takes.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { render } from '@testing-library/react';
import { OnlineDot } from '../src/components/OnlineDot';
import { StatusLine } from '../src/features/chat/StatusLine';
import { IdentityHeader } from '../src/features/settings/IdentityHeader';
import type { SocketStatus } from '../src/lib/ws';
import { useConnection } from '../src/stores/connection';
import { emptyTimeline } from '../src/stores/timeline';
import { sessions } from '../mock/fixtures';
import type { Session } from '../src/protocol/types';

const css = readFileSync(join(process.cwd(), 'src', 'components', 'ui.css'), 'utf8').replace(
  /\/\*[\s\S]*?\*\//g,
  '',
);

/** The body of the rule or at-rule introduced by `header`, braces balanced. */
function block(header: string): string {
  const start = css.indexOf(`${header} {`);
  expect(start, `${header} is not in ui.css`).toBeGreaterThan(-1);
  let depth = 0;
  for (let i = css.indexOf('{', start); i < css.length; i += 1) {
    if (css[i] === '{') depth += 1;
    if (css[i] === '}') {
      depth -= 1;
      if (depth === 0) return css.slice(css.indexOf('{', start) + 1, i);
    }
  }
  throw new Error(`${header} has no closing brace`);
}

const classesOf = (element: Element | null): string[] => [...(element as HTMLElement).classList];

describe('the dot of the connection', () => {
  afterEach(() => useConnection.setState({ status: 'idle' }));

  const classes = (status: SocketStatus): string[] => {
    useConnection.setState({ status });
    const { container, unmount } = render(<IdentityHeader />);
    const found = classesOf(container.querySelector('.settings-identity .dot'));
    unmount();
    return found;
  };

  it('is green and still while it is up', () => {
    expect(classes('open')).toEqual(['dot', 'working']);
    expect(block('.dot.working')).toContain('background: var(--running)');
    expect(block('.dot.working')).not.toContain('animation');
  });

  it('pulses amber while it is coming up', () => {
    expect(classes('connecting')).toEqual(['dot', 'waiting']);
    expect(block('.dot.waiting')).toContain('background: var(--attention)');
    expect(block('.dot.waiting')).toContain('rc-pulse');
  });

  it('is grey while it is down', () => {
    expect(classes('closed')).toEqual(['dot', 'off']);
    expect(block('.dot.off')).toContain('background: var(--idle)');
  });

  it('keeps its colour and stops pulsing under Reduce Motion', () => {
    const reduced = block('@media (prefers-reduced-motion: reduce)');

    expect(reduced).toContain('.dot.waiting');
    expect(reduced).toContain('animation: none');
    expect(reduced).not.toContain('background');
  });
});

describe('the dot of a device', () => {
  it('is green while it is online and a grey ring while it is not, and never moves', () => {
    const classes = (online: boolean) => classesOf(render(<OnlineDot online={online} />).container.firstElementChild);

    // Its update turns the ring round its mark instead.
    expect(classes(true)).toEqual(['dot', 'running']);
    expect(block('.dot.running')).toContain('background: var(--running)');
    expect(block('.dot.running')).not.toContain('animation');
    expect(classes(false)).toEqual(['dot', 'offline']);
    expect(block('.dot.offline')).toContain('box-shadow: inset 0 0 0 1.5px var(--idle)');
    expect(block('.dot.offline')).not.toContain('animation');
  });
});

describe('a session', () => {
  it('has no dot in the chat status line, whose ring turns while a turn runs, and only then', () => {
    const flaky = sessions.find((s) => s.session_id === 'ses-flaky') as Session;
    const ring = (session: Session) => {
      const { container } = render(
        <StatusLine
          session={session}
          deviceOnline
          timeline={emptyTimeline()}
        />,
      );
      expect(container.querySelector('.status-line .dot')).toBeNull();
      return container.querySelector('.status-line .agent-disc')?.getAttribute('data-ring');
    };

    expect(ring(flaky)).toBe('working');
    expect(ring({ ...flaky, state: 'starting' })).toBe('working');
    expect(ring({ ...flaky, state: 'needs_approval' })).toBe('waiting');
    expect(ring({ ...flaky, state: 'error' })).toBe('failed');
    expect(ring({ ...flaky, state: 'stopped' })).toBe('none');
  });
});
