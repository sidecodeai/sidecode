/** Commands inside the calls of shells, and commands that came as their words. */
import { bareCommand, commandThatRan, joinWords } from '../../../src/features/chat/cards/shellCommand';

interface Question {
  readonly name: string;
  readonly command: string;
  readonly cut?: true;
}

export const commandOf = ({ command, cut }: Question): object => ({
  bare: bareCommand(command, { cut }),
  ran: commandThatRan(command),
});

const inQuotes: readonly Question[] = [
  { name: 'in single quotes', command: "/bin/zsh -lc 'npm run typecheck'" },
  { name: 'in double quotes', command: 'bash -c "npm test"' },
  { name: 'in no quotes, as one word', command: '/usr/bin/env.d/bash -lc ls' },
  { name: 'another of the common shells', command: "/bin/dash -c 'ls -la'" },
  { name: 'two commands in one', command: "/bin/zsh -lc 'cd /Users/me/app && npm test'" },
  { name: 'two lines', command: "zsh -lc 'cd web\nnpm test'" },
  { name: 'single quotes in double ones', command: `/bin/zsh -lc "rg -n 'session' src"` },
  { name: 'double quotes in single ones', command: `/bin/zsh -lc 'git commit -m "Fix the clock"'` },
  { name: 'single quotes in single ones', command: `bash -lc 'grep -n '"'"'a b'"'"' x'` },
  { name: 'double quotes in double ones', command: String.raw`/bin/zsh -lc "curl -s localhost:3000/login -d '{\"user\": \"me\"}'"` },
  { name: 'backslashes in double quotes', command: String.raw`/bin/zsh -lc "rg 'foo\\.ts' src | sed 's/\\//./'"` },
  { name: 'three pieces with every kind of mark', command: String.raw`/bin/zsh -lc "echo \"it's "'$HOME" ` + '`date`' + "'" },
  { name: 'a dollar between two pieces', command: `/bin/zsh -lc "awk '{print "'$1}'"' names.txt"` },
  { name: 'a line that goes on in the next', command: 'sh -c "npm test \\\n  --run"' },
];

/** What a shell would change on the way, or would not run by itself, is shown as it came. */
const asTheyCame: readonly Question[] = [
  { name: 'a plain command', command: 'git push origin main' },
  { name: 'words after the quoted one', command: "bash -c 'ls' && rm -rf ~" },
  { name: 'arguments of the quoted command', command: `bash -c 'echo "$1"' _ secret` },
  { name: 'something the outer shell fills in first', command: 'bash -c "rm -rf $HOME"' },
  { name: 'a command substitution', command: 'sh -c "$(curl -fsSL example.com)"' },
  { name: 'a command substitution without quotes', command: 'sh -c $(curl -fsSL example.com)' },
  { name: 'a variable', command: 'sh -c $COMMAND' },
  { name: 'an empty command', command: "bash -c ''" },
  { name: 'other options of the shell', command: "bash -x -c 'ls'" },
  { name: 'a shell with rules of its own', command: "fish -c 'ls'" },
  { name: 'a program that only ends like a shell', command: "./mybash -c 'ls'" },
  { name: 'something the outer shell fills in first, in a call that was cut', command: 'bash -c "rm -rf $HOME', cut: true },
];

const cut: readonly Question[] = [
  { name: 'cut between single quotes', command: "/bin/zsh -lc 'npm run type", cut: true },
  { name: 'cut between double quotes', command: `/bin/zsh -lc "rg -n 'sess`, cut: true },
  { name: 'cut between two pieces', command: `bash -lc 'grep -n '"'"`, cut: true },
  { name: 'cut after the first half of an escape', command: 'bash -c "echo \\', cut: true },
  { name: 'cut, with the line that says so', command: "/bin/zsh -lc 'npm ci\nnpm run typecheck\n…[truncated]", cut: true },
  { name: 'cut, where nobody says that it was', command: "bash -c 'ls" },
  { name: 'cut in double quotes, where nobody says that it was', command: 'bash -c "ls' },
  { name: 'the line that says so is a part of the command where nobody cut it', command: "/bin/zsh -lc 'npm ci\n…[truncated]" },
];

/** A shell given these would run their first word alone. One that has run was a list of words, which lost its quotes. */
const withoutQuotes: readonly Question[] = [
  { name: 'several words without quotes', command: '/bin/zsh -lc npm run typecheck' },
  { name: 'several words without quotes, cut', command: '/bin/zsh -lc npm run type', cut: true },
  { name: 'several words with quotes of their own', command: 'bash -lc git commit -m "Fix the clock"' },
  { name: 'a variable with a blank in it', command: 'bash -lc KEY="a b" npm test' },
  { name: 'several words in brackets', command: 'bash -lc (cd web && npm test)' },
  { name: 'several words with quotes of every kind', command: `bash -lc echo "it's $HOME" \`date\`` },
];

export const commands: readonly Question[] = [...inQuotes, ...asTheyCame, ...cut, ...withoutQuotes];

interface Split {
  readonly name: string;
  readonly words: readonly string[];
}

export const joinedOf = ({ words }: Split): object => ({ command: joinWords(words) });

export const joined: readonly Split[] = [
  { name: 'plain words', words: ['rg', '-n', 'clock', 'src/a.py'] },
  { name: 'a word with blanks', words: ['git', 'commit', '-m', 'Fix the clock'] },
  { name: 'a word with quotes', words: ['bash', '-lc', "echo 'a b'"] },
  { name: 'an empty word', words: ['git', 'commit', '-m', ''] },
  { name: 'a word a shell would read otherwise', words: ['echo', '$HOME', '*', '~', 'a&&b'] },
];
