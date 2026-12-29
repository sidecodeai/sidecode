/** The terminal the mock gateway runs without a computer (A38): what it answers by itself. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FakeShell } from '../mock/shell';

/** A shell and what it has printed so far. */
function open() {
  const shell = new FakeShell('dev-mac-studio', '% ', 80, 24);
  let printed = '';
  const exited = vi.fn();
  shell.attach({ output: (data) => (printed += Buffer.from(data, 'base64').toString('utf8')), exited });
  const seen = (act: () => void): string => {
    printed = '';
    act();
    vi.runAllTimers();
    return printed;
  };
  return {
    exited,
    greet: () => seen(() => shell.greet()),
    /** The lines a command comes to, without the one it was typed in. */
    run: (line: string) =>
      seen(() => shell.input(Buffer.from(`${line}\r`).toString('base64')))
        .split('\r\n')
        .slice(1, -1),
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the mock terminal', () => {
  it('knows a few commands, gives back the rest as typed, and ends on exit', () => {
    const { greet, run, exited } = open();

    expect(greet()).toMatch(/^Last login: [^\r]+\r\n% $/);
    expect(run('pwd')).toEqual(['/Users/me']);
    expect(run('git status')).toEqual(['git status']);
    run('exit');
    expect(exited).toHaveBeenCalledWith(0);
  });
});
