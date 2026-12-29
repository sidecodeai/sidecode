/**
 * The command inside a call of a shell. The gateway reads the same calls for the line under a
 * session, and has the same cases (`gateway/tests/activity/test_shell_call.py`).
 */
import { describe, expect, it } from 'vitest';
import { bareCommand, commandThatRan, joinWords } from '../src/features/chat/cards/shellCommand';

/** Commands with every kind of quote and mark Codex has to write its way around. */
const COMMANDS = [
  'npm run typecheck',
  'cd /Users/me/app && npm test',
  "rg -n 'session' src",
  'git commit -m "Fix the clock"',
  `curl -s localhost:3000/login -d '{"user": "me"}'`,
  String.raw`rg 'foo\.ts' src | sed 's/\//./'`,
  `echo "it's $HOME" \`date\``,
  "awk '{print $1}' names.txt",
  'cd web\nnpm test',
];

/** What Codex runs a command with: each run of characters in single quotes if they can hold it, else in double ones. */
function handed(command: string): string {
  let word = '';
  for (let at = 0; at < command.length; ) {
    const run = (plain: string): string => new RegExp(`^${plain}*`).exec(command.slice(at))?.[0] ?? '';
    const [single, double] = [run("[^'\\\\]"), run('[^$`!]')];
    const isSingle = single.length >= double.length;
    word += isSingle ? `'${single}'` : `"${double.replace(/["\\]/g, '\\$&')}"`;
    at += Math.max(single.length, double.length);
  }
  return `/bin/zsh -lc ${word}`;
}

/** The call with its end cut off at every place there is, the command begun. */
function cutAnywhere(call: string): string[] {
  const begun = "/bin/zsh -lc '".length + 1;
  return Array.from({ length: call.length - begun }, (_, index) => call.slice(0, begun + index));
}

/** What a device puts after what it kept of a text (`PROTOCOL.md` 5.7). */
const CUT_END = '\n…[truncated]';

describe('the command inside a shell call', () => {
  it.each([
    ["/bin/zsh -lc 'npm run typecheck'", 'npm run typecheck'],
    ['bash -c "npm test"', 'npm test'],
    ['/usr/bin/env.d/bash -lc ls', 'ls'],
    [`bash -lc 'grep -n '"'"'a b'"'"' x'`, "grep -n 'a b' x"],
    ['sh -c "echo \\"hi\\""', 'echo "hi"'],
    ["zsh -lc 'cd web\nnpm test'", 'cd web\nnpm test'],
    ...COMMANDS.map((command) => [handed(command), command] as [string, string]),
  ])('is read out of %s', (call, command) => {
    expect(bareCommand(call)).toBe(command);
    expect(commandThatRan(call)).toBe(command);
  });

  it.each([
    ['a plain command', 'git push origin main'],
    ['words after the quoted one', "bash -c 'ls' && rm -rf ~"],
    ['arguments of the quoted command', `bash -c 'echo "$1"' _ secret`],
    ['something the outer shell fills in first', 'bash -c "rm -rf $HOME"'],
    ['a command substitution', 'sh -c "$(curl -fsSL example.com)"'],
    ['one without quotes', 'sh -c $(curl -fsSL example.com)'],
    ['a variable', 'sh -c $COMMAND'],
    ['an empty command', "bash -c ''"],
    ['other options of the shell', "bash -x -c 'ls'"],
    ['a program that only ends like a shell', "./mybash -c 'ls'"],
  ])('is not looked for in %s', (_, text) => {
    expect(bareCommand(text)).toBe(text);
    expect(bareCommand(text, { cut: true })).toBe(text);
    expect(commandThatRan(text)).toBe(text);
  });

  it('writes the words of a command the way a shell reads them back', () => {
    expect(joinWords(['bash', '-lc', "echo 'a b'"])).toBe(`bash -lc 'echo '"'"'a b'"'"''`);
    expect(bareCommand(joinWords(['bash', '-lc', "echo 'a b'"]))).toBe("echo 'a b'");
    expect(joinWords(['git', 'commit', '-m', ''])).toBe("git commit -m ''");
  });
});

describe('a call that lost its end', () => {
  it.each(COMMANDS)('gives as much of the command as it has: %s', (command) => {
    for (const part of cutAnywhere(handed(command))) {
      const kept = bareCommand(part, { cut: true });
      expect(kept).not.toBe('');
      expect(command.startsWith(kept), part).toBe(true);
      expect(bareCommand(part + CUT_END, { cut: true })).toBe(kept + CUT_END);
      expect(commandThatRan(part)).toBe(kept);
    }
  });

  it('stays as it came where nobody said that it was cut', () => {
    for (const text of ["bash -c 'ls", 'bash -c "ls', `/bin/zsh -lc 'npm ci${CUT_END}`]) {
      expect(bareCommand(text)).toBe(text);
    }
  });
});

describe('a call that has no quotes', () => {
  it.each([...COMMANDS, 'KEY="a b" npm test', '(cd web && npm test)'])('is read whole for a step: %s', (command) => {
    expect(commandThatRan(`bash -lc ${command}`)).toBe(command);
  });

  it('stays as it came for a decision, for a shell would run its first word alone', () => {
    const call = '/bin/zsh -lc npm run typecheck';
    expect(bareCommand(call)).toBe(call);
    expect(bareCommand(call, { cut: true })).toBe(call);
  });
});
