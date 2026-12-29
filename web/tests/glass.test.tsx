/**
 * The material the app floats on. jsdom paints nothing, so what a reader's
 * settings change about it is read from the stylesheets.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { EdgeFade } from '../src/components/EdgeFade';
import { Segmented } from '../src/components/Segmented';
import { contrast, token } from './contrast';

const css = (name: string): string =>
  readFileSync(join(process.cwd(), 'src', 'components', name), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

/** The bodies of every at-rule that opens with `header`, braces balanced. */
function atRules(sheet: string, header: string): string {
  let out = '';
  for (let from = sheet.indexOf(header); from !== -1; from = sheet.indexOf(header, from + 1)) {
    const open = sheet.indexOf('{', from);
    let depth = 0;
    for (let i = open; i < sheet.length; i += 1) {
      if (sheet[i] === '{') depth += 1;
      if (sheet[i] === '}' && --depth === 0) {
        out += sheet.slice(open + 1, i);
        break;
      }
    }
  }
  return out;
}

const REDUCED = '@media (prefers-reduced-transparency: reduce)';
const CONTRAST = '@media (prefers-contrast: more)';
const NO_BLUR = '@supports not (';
const FORCED = '@media (forced-colors: active)';
const REDUCED_OR_FORCED = `${REDUCED}, (forced-colors: active)`;

describe('the glass', () => {
  it('turns solid for a reader who asked for less transparency, and where nothing can be blurred', () => {
    const glass = css('glass.css');
    expect(atRules(glass, REDUCED)).toMatch(
      /--glass-body: #f9f9fa;\s*--glass-flat-body: #f9f9fa;\s*--sheet: #f9f9fa;/,
    );
    expect(atRules(glass, REDUCED)).toMatch(/\.glass,\s*\.sheet,\s*\.popover-panel \{[^}]*backdrop-filter: none;/);
    expect(atRules(glass, NO_BLUR)).toMatch(/--glass-body: #f9f9fa;\s*--sheet: #f9f9fa;/);
  });

  it('is one sheet under a panel and under the card of a page', () => {
    expect(css('glass.css')).toMatch(/\n\.sheet,\s*\.popover-panel \{\s*background: var\(--sheet\);/);
    expect(css('popover.css')).not.toMatch(/background: var\(--sheet\)|backdrop-filter/);
  });

  it('has a line all the way round for a reader who asked for more contrast, and none for anyone else', () => {
    const glass = css('glass.css');
    expect(glass).toMatch(/--contrast-line: 0 0 #0000;/);
    // Inside the edge, so nothing changes its size and the outline is left to the focus.
    expect(atRules(glass, CONTRAST)).toMatch(/--contrast-line: inset 0 0 0 1px #6d6d70;/);
    expect(atRules(glass, CONTRAST)).toMatch(/\.glass::before,\s*\.glass-flat::before \{[^}]*\bmask: none;/);

    const lined = [...`${glass}${css('ui.css')}${css('overlay.css')}`.matchAll(/([^{}]*)\{[^{}]*var\(--contrast-line\)/g)];
    expect(lined.map(([, selector]) => selector?.trim().replace(/\s+/g, ' '))).toEqual([
      '.glass::before',
      '.glass-flat::before',
      '.sheet, .popover-panel',
      '.page-card.sheet',
      '.segmented',
      '.modal',
    ]);
  });

  it('is not what a choice on a card lies in: nothing slides under it, so its track is flat', () => {
    render(<Segmented value="a" options={[{ value: 'a', label: 'A' }]} onChange={vi.fn()} ariaLabel="Pick one" />);
    expect(screen.getByRole('group', { name: 'Pick one' }).className).not.toMatch(/glass/);
    const track = /\n\.segmented \{([^}]*)\}/.exec(css('ui.css'))?.[1];
    expect(track).toMatch(/background: color-mix\(in srgb, var\(--fill-count\) 50%, transparent\);/);
    expect(track).not.toMatch(/inset|backdrop-filter/);
  });

  it('is not what a button on a card or in a dialog is made of: a flat grey, a step darker than on the page', () => {
    expect(css('ui.css')).toMatch(
      /\.group-card,\s*\.page-card,\s*\.modal \{\s*--surface-muted: var\(--fill-count\);\s*--surface-active: var\(--fill-selected\);\s*\}/,
    );
  });

  it('starts a corner early only where the browser draws the curve that needs it', () => {
    const glass = css('glass.css');
    expect(glass).toMatch(/\.squircle \{\s*border-radius: var\(--r\);\s*\}/);
    expect(atRules(glass, '@supports (corner-shape: superellipse(1.7))')).toMatch(
      /border-radius: calc\(var\(--r\) \* 1\.528\);\s*corner-shape: superellipse\(1\.7\);/,
    );
  });
});

/**
 * A page scrolls under the glass, black buttons and all. What the filter makes of
 * the greys behind it is worked out here as a browser does it, a function at a time:
 * with every digit from one to the next, or, as Firefox, with whole levels.
 */
describe.each([
  ['every digit', (level: number) => level],
  ['whole levels', Math.round],
])('the glass over what slides by under it, in a browser that keeps %s', (_, keep) => {
  const rule = /\n\.glass \{([^}]*)\}/.exec(css('glass.css'))?.[1] ?? '';
  const filters = [...rule.matchAll(/backdrop-filter: ([^;]*);/g)].map(([, value]) => value ?? '');

  /** A grey behind the glass, and what is drawn there. */
  const through = (grey: number): number =>
    [...(filters[0] ?? '').matchAll(/(contrast|brightness)\(([\d.]+)\)/g)].reduce((level, [, name, by]) => {
      const drawn = name === 'contrast' ? (level - 127.5) * Number(by) + 127.5 : level * Number(by);
      return keep(Math.min(255, Math.max(0, drawn)));
    }, grey);

  /**
   * The darkest it gets behind any words, as measured: a black button right under the second line
   * of a conversation's title, blurred, and half gone in the fade of the page's edge.
   */
  const BLACK_BUTTON = 122;
  /** The faintest words on glass, and how many levels its own shades take from what is behind them. */
  const WORDS = { 'text-group': 1, 'text-verb': 4, 'text-placeholder': 4 };
  const [page] = token('canvas');

  it('is as light over the empty page as the solid body that stands in for it', () => {
    expect(filters).toHaveLength(2);
    expect(filters[0]).toBe(filters[1]);
    expect(Math.abs(through(page) - 0xf9)).toBeLessThan(0.5);
  });

  it('keeps the faintest words that stand on it readable over a black button', () => {
    for (const [words, shade] of Object.entries(WORDS)) {
      const ground = through(BLACK_BUTTON) - shade;
      expect(contrast(token(words), [ground, ground, ground]), words).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('still lets a little of it through, or it would be a white board', () => {
    expect(through(page) - through(BLACK_BUTTON)).toBeGreaterThan(3);
  });

  it('has no colour of its own, which would deepen the faint shades drawn over it', () => {
    expect(css('glass.css')).toMatch(/^\s*:root \{\s*--glass-body: transparent;/);
  });
});

/** Windows' contrast themes: no shadow, no gradient, one colour under everything. */
describe('a system that chooses every colour itself', () => {
  const forced = atRules(css('glass.css'), FORCED);
  /** What the rules whose selector names `name` set. */
  const said = (name: string): string =>
    [...forced.matchAll(/([^{}]*)\{([^{}]*)\}/g)]
      .filter(([, selector]) => selector?.split(/[\s,>()]+/).includes(name))
      .map(([, , body]) => body)
      .join('');

  it('gets a line inside the edge of whatever has a body, where it moves nothing', () => {
    for (const name of ['.glass', '.glass-flat', '.sheet', '.modal', '.segmented', '.popover-panel']) {
      expect(said(name), name).toMatch(/outline: 1px solid CanvasText( !important)?;\s*outline-offset: -1px/);
    }
    for (const name of ['.btn', '.ink-glass', '.danger-glass', '.round-btn', '.switch']) {
      expect(said(name), name).toMatch(/outline: 1px solid ButtonBorder;\s*outline-offset: -1px;/);
    }
    // At no weight, so a control's focus ring is drawn and not the line. A panel, which
    // takes the focus to be read out and has no ring, keeps its line then.
    expect(forced).toMatch(/:where\(\.glass, [^)]*\) \{\s*outline: 1px solid CanvasText;/);
    expect(forced).toMatch(/:where\(\.btn, [^)]*\) \{\s*outline: 1px solid ButtonBorder;/);
    expect(said('.popover-panel')).toMatch(/CanvasText !important;/);
  });

  it('gets no line round the card of a page on a phone, which is the page there', () => {
    expect(atRules(css('ui.css'), '@media (max-width: 640px)')).toMatch(/\.page-card\.sheet \{[^}]*outline: none;/);
  });

  it('shows what is chosen, and what is on, in its colour for that', () => {
    for (const name of ['.tab.active', '.settings-nav-item.active', '.segmented', '.switch', '.chat-menu-switch']) {
      expect(said(name), name).toMatch(/--ink: Highlight;\s*--fill-selected: Highlight;[^}]*forced-color-adjust: none;/);
    }
    for (const name of ['.session-item.active', '.command-row.active', '.start-agent:has', '.speed-toggle.on']) {
      expect(said(name), name).toMatch(/outline: 2px solid Highlight;/);
    }
  });

  it('leaves a mark that is only a fill its colour, and the ink that of the words', () => {
    for (const name of ['.dot', '.agent-disc-ring', '.stop-mark', '.menu-item.selected::after']) {
      expect(said(name), name).toMatch(/color: CanvasText;\s*forced-color-adjust: none;/);
    }
  });

  it('has nothing to blur, and no wash to pale what scrolls under a bar: both are solid', () => {
    expect(atRules(css('glass.css'), REDUCED_OR_FORCED)).toMatch(/--sheet: #f9f9fa;/);
    expect(atRules(css('edgeFade.css'), REDUCED_OR_FORCED)).toMatch(/\.edge-fade > i \{\s*display: none;/);
    expect(atRules(css('edgeFade.css'), FORCED)).toMatch(/\.edge-fade::after \{\s*background: Canvas;/);
  });

  it('is answered for no class that nothing draws any more', () => {
    const src = join(process.cwd(), 'src');
    const drawn = readdirSync(src, { recursive: true, encoding: 'utf8' })
      .filter((file) => file.endsWith('.tsx'))
      .map((file) => readFileSync(join(src, file), 'utf8'))
      .join('\n');
    const selectors = [...forced.matchAll(/([^{}]*)\{/g)].map(([, selector]) => selector).join('');
    const names = new Set([...selectors.matchAll(/\.([a-z][a-z-]*)/g)].map(([, name]) => name ?? ''));
    expect(names.size).toBeGreaterThan(30);
    expect([...names].filter((name) => !new RegExp(`['"\`\\s]${name}['"\`\\s]`).test(drawn))).toEqual([]);
  });
});

describe('the fade at the edge of a scrolling pane', () => {
  it('is a picture alone, which no pointer meets', () => {
    const { container } = render(<EdgeFade edge="bottom" />);
    const fade = container.querySelector('.edge-fade');
    expect(fade).toHaveAttribute('aria-hidden', 'true');
    expect(fade).toHaveAttribute('data-edge', 'bottom');
    expect(css('edgeFade.css')).toMatch(/\.edge-fade \{[^}]*pointer-events: none;/);
  });

  it('blurs nothing for a reader who asked for less transparency', () => {
    expect(atRules(css('edgeFade.css'), REDUCED)).toMatch(/\.edge-fade > i \{\s*display: none;/);
  });
});
