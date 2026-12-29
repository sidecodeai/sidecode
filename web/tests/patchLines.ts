/** A change says how many lines each part of it has, which has to be what the part shows. */
import { expect } from 'vitest';
import type { DiffInfo } from '../src/protocol/types';

const PART = /^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@.*\n((?:[-+ ].*(?:\n|$))*)/gm;

/** Right before the names of a file: a patch can be of several, one after another. */
const FILE = /^(?=--- .*\n\+\+\+ .*\n@@)/m;

export function expectCounted({ path, patch = '' }: DiffInfo): void {
  const parts = patch.split(FILE).flatMap((file) => [...file.matchAll(PART)]);
  expect(patch, path).toContain(`+++ b/${path}`);
  expect(parts.length, path).toBeGreaterThan(0);
  for (const [, before = 0, after = 0, body = ''] of parts) {
    const lines = body.split('\n').filter(Boolean);
    expect(lines.filter((line) => !line.startsWith('+')).length, path).toBe(Number(before));
    expect(lines.filter((line) => !line.startsWith('-')).length, path).toBe(Number(after));
  }
}
