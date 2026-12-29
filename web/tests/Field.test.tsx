/**
 * A form's field (`Field.tsx`) and what a form was refused for (`refusal.ts`).
 * The reason stands under the field it is about, which is marked and described
 * by it, and goes as soon as what was refused is changed.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, render, renderHook, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Field, FormError } from '../src/components/Field';
import { refusedAt, useRefusal } from '../src/lib/refusal';

const box = (name: string): HTMLElement => screen.getByRole('textbox', { name });

describe('a field', () => {
  it('is named by its label, and says nothing more while nothing is wrong', () => {
    render(<Field label="Name" placeholder="A name" />);
    expect(box('Name')).toHaveAttribute('placeholder', 'A name');
    expect(box('Name')).not.toHaveAttribute('aria-invalid');
    expect(box('Name')).not.toHaveAttribute('aria-describedby');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says under it why what is in it was refused, and is described by that', () => {
    render(<Field id="name" label="Name" error="Taken." />);
    expect(box('Name')).toHaveAttribute('aria-invalid', 'true');
    expect(box('Name')).toHaveAccessibleDescription('Taken.');
    expect(box('Name').nextElementSibling).toBe(screen.getByRole('alert'));
  });

  it('says under it what it asks for, beside a refusal too, and once where the two are one sentence', () => {
    const { rerender } = render(<Field label="Name" note="Ten letters." />);
    expect(box('Name')).toHaveAccessibleDescription('Ten letters.');
    expect(box('Name')).not.toHaveAttribute('aria-invalid');
    expect(screen.queryByRole('alert')).toBeNull();

    rerender(<Field label="Name" note="Ten letters." error="Taken." />);
    expect(box('Name')).toHaveAccessibleDescription('Taken. Ten letters.');

    rerender(<Field label="Name" note="Ten letters." error="Ten letters." />);
    expect(box('Name')).toHaveAccessibleDescription('Ten letters.');
    expect(screen.getAllByText('Ten letters.')).toEqual([screen.getByRole('alert')]);
  });

  it('can be refused with another, under which the reason is said once for both', () => {
    render(
      <>
        <Field label="Email" refused />
        <Field label="Code" error="They do not go together." />
      </>,
    );
    expect(box('Email')).toHaveAttribute('aria-invalid', 'true');
    expect(box('Email')).not.toHaveAccessibleDescription();
    expect(screen.getAllByRole('alert')).toHaveLength(1);
  });

  it('shares its line with a button, and has the reason under both', () => {
    render(<Field label="Code" error="Wrong." beside={<button type="button">Send</button>} />);
    const line = box('Code').parentElement as HTMLElement;
    expect(line).toContainElement(screen.getByRole('button', { name: 'Send' }));
    expect(line.nextElementSibling).toBe(screen.getByRole('alert'));
  });
});

describe('the refusal of a form', () => {
  it('is said at the field it is about, or else at the end of the form', () => {
    const taken = { text: 'Taken.', field: 'name' as const };
    expect(refusedAt(taken, 'name')).toBe('Taken.');
    expect(refusedAt(taken, null)).toBeNull();
    expect(refusedAt({ text: 'Try later.', field: null }, null)).toBe('Try later.');
    expect(refusedAt(null, null)).toBeNull();
  });

  it('goes with a change of what was refused, and of nothing else', () => {
    const { result } = renderHook(() => useRefusal<'name' | 'code'>());

    act(() => result.current.refuse({ text: 'Taken.', field: 'name' }));
    act(() => result.current.changed('code'));
    expect(result.current.refusal?.text).toBe('Taken.');
    act(() => result.current.changed('name'));
    expect(result.current.refusal).toBeNull();

    act(() => result.current.refuse({ text: 'Try later.', field: null }));
    act(() => result.current.changed('name', 'code'));
    expect(result.current.refusal?.text).toBe('Try later.');
  });

  it('takes no room while there is none', () => {
    const { container } = render(<FormError text={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  describe('in a dialog that scrolls', () => {
    afterEach(() => vi.restoreAllMocks());

    it('comes into sight each time there is something new to say, and not otherwise', () => {
      const shown: Element[] = [];
      vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(function (this: Element, how) {
        expect(how).toEqual({ block: 'nearest' });
        shown.push(this);
      });
      const { rerender } = render(<FormError text={null} />);
      expect(shown).toEqual([]);

      rerender(<FormError text="Try later." />);
      expect(shown).toEqual([screen.getByRole('alert')]);
      rerender(<FormError text="Try later." />);
      expect(shown).toHaveLength(1);
      rerender(<FormError text="No connection." />);
      expect(shown).toHaveLength(2);
    });
  });
});

/** jsdom paints nothing, so how a form's controls look is read from the stylesheet. */
const css = readFileSync(join(process.cwd(), 'src', 'components', 'ui.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

describe('the line around a field', () => {
  const focus = [...css.matchAll(/\.field:focus,\s*\.field:focus-visible \{([^}]*)\}/g)].map((match) => match[1] ?? '');

  it('is one in focus: the ring lies over the edge, in a soft light', () => {
    expect(focus[0]).toMatch(/border-color: var\(--edge-focus\);/);
    expect(focus[0]).toMatch(/outline: 1\.5px solid var\(--edge-focus\);\s*outline-offset: -1\.5px;/);
    expect(focus[0]).toMatch(/box-shadow: 0 0 0 3px var\(--halo\);/);
  });

  it('is thick and has no light for a reader who asked for more contrast', () => {
    expect(focus[1]).toMatch(/outline-width: 3px;[\s\S]*box-shadow: none;/);
  });

  it('is red once what is in it was refused', () => {
    expect(css).toMatch(/\.field\[aria-invalid='true'\] \{\s*--edge: var\(--state-fail\);\s*--edge-focus: var\(--state-fail\);/);
  });
});

/** The browser's own control underneath: what is pressed, focused and read out is unchanged. */
describe('the box one ticks', () => {
  it('is drawn as an answer of a question is: an edge, then ink with a white tick', () => {
    const empty = /\n\.check-line > input \{([^}]*)\}/.exec(css)?.[1];
    expect(empty).toMatch(/appearance: none;/);
    expect(empty).toMatch(/width: 18px;\s*height: 18px;/);
    expect(empty).toMatch(/border: 1\.5px solid var\(--edge\);\s*border-radius: 5px;/);
    const ticked = /\n\.check-line > input:checked \{([^}]*)\}/.exec(css)?.[1];
    expect(ticked).toMatch(/--edge: var\(--ink\);\s*background: var\(--ink\)\s*url\("data:image\/svg\+xml,[^"]*stroke='%23fff'/);
  });

  it('is pale while it cannot be ticked, and leaves the ring of the focus as it is everywhere', () => {
    expect(css).toMatch(/\.check-line > input:disabled \{\s*opacity: 0\.45;/);
    expect(css).not.toMatch(/\.check-line[^{]*\{[^}]*outline/);
  });

  it('has a darker edge for a reader who asked for more contrast, and the system’s look in its own colours', () => {
    expect(css).toMatch(/\(prefers-contrast: more\) \{\s*\.check-line > input:not\(:checked\) \{\s*--edge: var\(--text-verb\);/);
    expect(css).toMatch(/\(forced-colors: active\) \{\s*\.check-line > input \{\s*appearance: auto;/);
  });
});
