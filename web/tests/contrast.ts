/**
 * How well words stand out from what is under them, as WCAG 2 counts it. jsdom
 * paints nothing that could be measured, so it is worked out from the tokens.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/** Red, green and blue, each from 0 to 255. */
export type Colour = [number, number, number];

const tokens = readFileSync(join(process.cwd(), 'src', 'styles', 'tokens.css'), 'utf8');

/** A token's colour for a reader who asked for nothing special; over `under`, where it is see-through. */
export function token(name: string, under: Colour = [255, 255, 255]): Colour {
  const value = new RegExp(`\\n  --${name}: ([^;]+);`).exec(tokens)?.[1] ?? '';
  const [red = NaN, green = NaN, blue = NaN, alpha = 1] = value.startsWith('#')
    ? [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16))
    : (value.match(/[\d.]+/g) ?? []).map(Number);
  const mixed = (level: number, below: number): number => level * alpha + below * (1 - alpha);
  return [mixed(red, under[0]), mixed(green, under[1]), mixed(blue, under[2])];
}

function luminance([red, green, blue]: Colour): number {
  const linear = (level: number): number =>
    level / 255 <= 0.04045 ? level / 255 / 12.92 : ((level / 255 + 0.055) / 1.055) ** 2.4;
  return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue);
}

/** 1 for one colour on itself, 21 for black on white. */
export function contrast(one: Colour, other: Colour): number {
  const [a, b] = [luminance(one), luminance(other)];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}
