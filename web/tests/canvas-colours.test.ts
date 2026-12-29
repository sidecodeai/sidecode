/**
 * The colours of the page that something other than a stylesheet draws: the
 * browser's own bars, the splash of the installed app and the terminal's
 * emulator cannot read a token, so each repeats one and has to change with it.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';
import { terminalTheme } from '../src/features/devices/terminalTheme';

const file = (...path: string[]): string => readFileSync(join(process.cwd(), ...path), 'utf8');

const token = (name: string): string | undefined =>
  new RegExp(`${name}: (#[0-9a-f]{6});`).exec(file('src', 'styles', 'tokens.css'))?.[1];

it('gives the browser and the installed app the canvas', () => {
  const canvas = token('--canvas');
  expect(canvas).toBeDefined();
  expect(/name="theme-color" content="([^"]+)"/.exec(file('index.html'))?.[1]?.toLowerCase()).toBe(canvas);
  const manifest = JSON.parse(file('public', 'manifest.webmanifest')) as Record<string, string>;
  expect(manifest.background_color?.toLowerCase()).toBe(canvas);
  expect(manifest.theme_color?.toLowerCase()).toBe(canvas);
});

it('gives the terminal the surface it stands on', () => {
  const surface = token('--surface-sunken');
  expect(surface).toBeDefined();
  expect(terminalTheme?.background).toBe(surface);
  expect(terminalTheme?.cursorAccent).toBe(surface);
});
