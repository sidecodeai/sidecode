/**
 * How a command's row shares its line (`commandMenu.css`): the name is whole, the argument has its own
 * width but at most half of what the name leaves, and the description has all the rest. jsdom lays nothing
 * out, so the widths are worked out here from the declarations, as CSS Flexbox § 9.7 does.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(join(process.cwd(), 'src/features/chat/commandMenu.css'), 'utf8').replace(
  /\/\*[\s\S]*?\*\//g,
  '',
);
const rules = css.split('}').map((rule) => rule.split('{').map((part) => part.trim()));
/** What the rule with exactly this selector says of `property`. */
function said(selector: string, property: string): string | undefined {
  const [, body = ''] = rules.find(([of]) => of === selector) ?? [];
  const declarations = body.split(';').map((line) => line.split(':').map((part) => part.trim()));
  return declarations.find(([name]) => name === property)?.[1];
}

interface Item {
  basis: number;
  grow: number;
  shrink: number;
  max: number;
}
/** One of the three as the line has it, whose words are `own` px wide. */
function item(selector: string, own: number): Item {
  const flex = said(selector, 'flex') ?? 'initial';
  const max = said(selector, 'max-width') === 'max-content' ? own : Infinity;
  if (flex === 'none') return { grow: 0, shrink: 0, basis: own, max };
  if (flex === 'initial') return { grow: 0, shrink: 1, basis: own, max };
  if (flex === '1') return { grow: 1, shrink: 1, basis: 0, max };
  throw new Error(`${selector}: flex ${flex} is not worked out here`);
}

const sum = (widths: number[]): number => widths.reduce((all, width) => all + width, 0);
const held = ({ max }: Item, width: number): number => Math.max(0, Math.min(width, max));

function laidOut(room: number, items: Item[]): number[] {
  const grows = sum(items.map((each) => held(each, each.basis))) < room;
  const weight = ({ grow, shrink, basis }: Item): number => (grows ? grow : shrink * basis);
  const done = new Map<Item, number>();
  // Every pass settles one of them at least.
  for (let pass = 0; pass < items.length; pass += 1) {
    const open = items.filter((each) => !done.has(each));
    const free = room - sum([...done.values()]) - sum(open.map(({ basis }) => basis));
    const share = free / (sum(open.map(weight)) || Infinity);
    const aimed = open.map((each) => each.basis + share * weight(each));
    const off = sum(open.map((each, i) => held(each, aimed[i]!))) - sum(aimed);
    open.forEach((each, i) => {
      const width = held(each, aimed[i]!);
      if (off === 0 || (off < 0 ? width < aimed[i]! : width > aimed[i]!)) done.set(each, width);
    });
  }
  return items.map((each) => done.get(each)!);
}

/** The widths in a box `width` px wide, its padding included. */
function line(box: string, width: number, name: number, description: number, argument: number | null): number[] {
  const items = [item('.command-name', name), item('.command-desc', description)];
  if (argument !== null) items.push(item('.command-arg', argument));
  const side = Number(/^\d+px (\d+)px$/.exec(said(box, 'padding') ?? '')?.[1]);
  const gap = parseInt(said(box, 'gap') ?? '', 10);
  return laidOut(width - 2 * side - gap * (items.length - 1), items);
}

describe('the line of a command', () => {
  it.each([
    ['cuts a long argument at half in a narrow row', 355, 310, [100, 107.5, 107.5]],
    ['leaves a short one whole there', 355, 40, [100, 175, 40]],
    ['gives the description all of it without one', 355, null, [100, 225]],
    ['leaves both whole in a wide row', 900, 310, [100, 450, 310]],
    ['has a short one at the end of a wide row', 900, 40, [100, 720, 40]],
  ])('%s', (_, row, argument, widths) => {
    expect(line('.command-row', row, 100, 300, argument)).toEqual(widths);
  });

  it('is shared the same way in the hint', () => {
    expect(line('.command-hint.popover-panel', 355, 100, 300, 310)).toEqual([100, 102.5, 102.5]);
    expect(line('.command-hint.popover-panel', 355, 100, 300, 40)).toEqual([100, 165, 40]);
  });
});
