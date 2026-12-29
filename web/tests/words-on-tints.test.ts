/**
 * Small words and what they stand on. The colours that are for words can be read
 * on the page, on a panel and in a field. A tint takes from what stands on it, so
 * what is quiet on the page is darker on a chosen row, and amber, green and red
 * have a darker shade for words than for a mark. Counts, durations and times
 * (`--text-extra`) are fainter than all of these, and meant to be.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { contrast, token, type Colour } from './contrast';

/** What a panel and a dialog come to over the page. */
const PANEL: Colour = [249, 249, 250];

/** The token that the rule with this selector gives its words. */
function wordsOf(path: string, selector: string): string {
  const css = readFileSync(join(process.cwd(), 'src', path), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const at = css.indexOf(`\n${selector} {`);
  expect(at, `${selector} has no rule`).toBeGreaterThan(-1);
  return /\scolor: var\(--([\w-]+)\)/.exec(css.slice(at, css.indexOf('}', at)))?.[1] ?? '';
}

describe('small words', () => {
  it.each([
    'text-preview',
    'text-verb',
    'text-object',
    'text-group',
    'text-placeholder',
    'ink-secondary',
    'ink-tertiary',
    'state-wait-text',
    'state-fail-text',
    'state-fail-quiet',
    'running-text',
    'link',
  ])('can be read in --%s on the page, on a panel and in a field', (words) => {
    for (const ground of [token('canvas'), PANEL, token('surface')]) {
      expect(contrast(token(words), ground)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it.each(['text-preview', 'text-verb', 'text-object', 'ink-secondary', 'state-wait-text', 'state-fail-text'])(
    'can be read in --%s with the pointer on their row',
    (words) => {
      const row = token('hover', token('canvas'));
      expect(contrast(token(words), row)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it.each([
    ['features/chat/cards.css', '.option-note', 'fill-bubble'],
    ['features/chat/cards.css', '.question-option > input:checked ~ .option-words > .option-note', 'fill-selected'],
    ['features/chat/commandMenu.css', '.command-row.active > :is(.command-desc, .command-arg)', 'hover-selected'],
    ['features/live/live.css', '.live-transcript-empty', 'surface-muted'],
    ['features/live/live.css', '.live-who', 'surface-muted'],
    ['features/live/live.css', '.live-who', 'running-soft'],
    ['features/live/live.css', '.live-draft-title', 'attention-soft'],
    ['features/live/live.css', '.live-draft-to', 'attention-soft'],
    ['features/live/live.css', '.live-error', 'attention-soft'],
    ['features/connect/connect.css', '.connect-caution', 'attention-soft'],
    ['components/ui.css', '.badge.warn', 'attention-soft'],
  ])('can be read where %s has %s, on --%s', (path, selector, ground) => {
    expect(contrast(token(wordsOf(path, selector)), token(ground, PANEL))).toBeGreaterThanOrEqual(4.5);
  });
});
