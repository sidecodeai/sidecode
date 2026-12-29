/**
 * A command of Codex the way a device reports it. Codex hands every command to
 * a shell, and the title and the input of the step both are the whole call:
 * what an app shows is the command inside, which it has to read out of it.
 */
import { joinWords } from '../src/features/chat/cards/shellCommand';

export const shellCall = (command: string): string => joinWords(['/bin/zsh', '-lc', command]);
