/**
 * Code is read mark by mark. The face it is set in would draw `!=` or `=>` as
 * one sign, so what stands on the page would not be what was written; the rule
 * that keeps the marks apart is said once, for every element code is set in.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

it('joins no two marks into one, in no code and not in the terminal', () => {
  const css = readFileSync(join(process.cwd(), 'src', 'styles', 'base.css'), 'utf8');
  const rule = /code,\s*kbd,\s*pre,\s*samp,\s*\.mono,\s*\.xterm \{([^}]*)\}/.exec(css);
  expect(rule?.[1]).toMatch(/font-variant-ligatures: none;/);
});
