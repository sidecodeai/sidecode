/**
 * Chinese is set with a little air where it meets Latin letters and digits. Safari
 * leaves that air out of the width of a box with a button, a checkbox or anything
 * positioned in it, so a list in an answer and a date in a row broke in two with
 * room beside them.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

it('adds the air in every browser but Safari', () => {
  const css = readFileSync(join(process.cwd(), 'src', 'styles', 'base.css'), 'utf8');
  expect(css).toMatch(/\nbody \{[^}]*text-autospace: normal;/);
  expect(css).toMatch(/@supports \(-webkit-hyphens: none\) \{\s*body \{\s*text-autospace: no-autospace;/);
});
