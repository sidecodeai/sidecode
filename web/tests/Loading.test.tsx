/**
 * What stands where a list is awaited (`src/components/Loading.tsx`): an empty
 * place, the app's spinner once that has taken longer than a moment, and under it
 * why once the connection is lost. Where these are is the stylesheet's, which
 * jsdom does not run, so its rules are read.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { Loading } from '../src/components/Loading';
import { useConnection } from '../src/stores/connection';
import { strings } from '../src/strings';

const css = readFileSync(join(process.cwd(), 'src', 'components', 'loading.css'), 'utf8');

afterEach(() => useConnection.setState({ lostSince: null }));

describe('Loading', () => {
  it('shows a spinner and no word, and tells a screen reader that it is loading', () => {
    const { container } = render(<Loading />);
    const place = container.querySelector('.loading') as HTMLElement;

    expect(place.querySelector('.spinner')).toHaveAttribute('aria-hidden', 'true');
    expect(place.textContent).toBe(strings.common.loading);
    expect(screen.getByText(strings.common.loading)).toHaveClass('sr-only');
  });

  it('is out of sight for its first 400 ms', () => {
    expect(css).toMatch(/\n\.loading \{[^}]*animation: loading-in 0s 400ms backwards;/);
    expect(css).toMatch(/@keyframes loading-in \{\s*from \{\s*opacity: 0;\s*\}\s*\}/);
  });

  it('says under the spinner that the connection is lost, until it is back', () => {
    const { container } = render(<Loading />);
    const words = container.querySelector('.loading-lost') as HTMLElement;
    // Heard once: it changes in a place that was there before, and that is not busy.
    expect(words).toHaveAttribute('aria-live', 'polite');
    expect(words.closest('[aria-busy]')).toBeNull();
    expect(words).toBeEmptyDOMElement();

    act(() => useConnection.setState({ lostSince: 1 }));
    expect(container.querySelector('.loading-lost')).toBe(words);
    expect(words).toHaveTextContent(strings.connection.offline);
    // The spinner stays where it was.
    expect(css).toMatch(/\n\.loading-lost \{\s*position: absolute;/);

    act(() => useConnection.setState({ lostSince: null }));
    expect(words).toBeEmptyDOMElement();
  });

  it('leaves that to a page that says it elsewhere', () => {
    useConnection.setState({ lostSince: 1 });
    render(<Loading quiet />);
    expect(screen.queryByText(strings.connection.offline)).toBeNull();
  });
});
