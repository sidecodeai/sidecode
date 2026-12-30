/**
 * A82 — the slash commands the app has itself: each opens a control that is there anyway, and none is
 * sent to the agent (`protocol/PROTOCOL.md`, rule 30). How they stand beside the device's is in
 * `commands.ts`, and the cases of both are in `fixtures/interface/app-commands.json`.
 */
import { strings } from '../../strings';

/** What a command of the app's opens. */
export type AppControl = 'resume' | 'new' | 'model' | 'effort' | 'speed' | 'permissions' | 'rename';

export interface AppCommand {
  readonly name: string;
  readonly does: AppControl;
  /** Stands for what may follow the name. Without one, words behind it change nothing. */
  readonly argument?: string;
  readonly description: string;
}

/** In the order they are listed. */
const DOES = {
  resume: 'resume',
  new: 'new',
  clear: 'new',
  model: 'model',
  effort: 'effort',
  fast: 'speed',
  permissions: 'permissions',
  rename: 'rename',
} as const satisfies Record<string, AppControl>;

const NAMES = Object.keys(DOES) as (keyof typeof DOES)[];

/** All of them, in the interface's language. */
export const appCommands = (): AppCommand[] =>
  NAMES.map((name) => ({ name, does: DOES[name], ...strings.appCommands[name] }));

/**
 * Names that mean something only in a terminal: they change what is on its screen, or open a panel there.
 * An agent would take one for a question and answer it, so alone it is not sent.
 */
export const TERMINAL_ONLY: readonly string[] = [
  'add-dir',
  'advisor',
  'agents',
  'bug',
  'color',
  'config',
  'context',
  'copy',
  'cost',
  'exit',
  'export',
  'feedback',
  'help',
  'hooks',
  'hotkeys',
  'ide',
  'keybindings',
  'keymap',
  'login',
  'logout',
  'mcp',
  'memory',
  'mouse',
  'output-style',
  'plugin',
  'quit',
  'reload-plugins',
  'rewind',
  'sandbox',
  'settings',
  'stats',
  'statusline',
  'tasks',
  'terminal-setup',
  'theme',
  'upgrade',
  'usage',
  'vim',
];
