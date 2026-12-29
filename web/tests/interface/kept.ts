import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const FOLDER = join(process.cwd(), '..', 'fixtures', 'interface');
const REWRITES = process.env.UPDATE_INTERFACE_CASES === '1';

/** What a test says where a file and the app disagree. */
export const HOW = 'UPDATE_INTERFACE_CASES=1 npx vitest run tests/interface writes what the app answers now';

/** The text of `<file>.json`, which is written anew first when that is asked for. */
export function fileKept(file: string, print: () => string): string {
  const path = join(FOLDER, `${file}.json`);
  if (REWRITES) {
    mkdirSync(FOLDER, { recursive: true });
    writeFileSync(path, print());
  }
  return existsSync(path) ? readFileSync(path, 'utf8') : '{}';
}
