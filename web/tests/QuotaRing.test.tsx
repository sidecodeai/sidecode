import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { QuotaRing } from '../src/components/QuotaRing';

const drawn = (...left: number[]): SVGCircleElement[] => {
  const { container } = render(<QuotaRing agent="codex" arcs={left.map((value) => ({ left: value }))} />);
  return [...container.querySelectorAll<SVGCircleElement>('.quota-left')];
};

/** How much of its circle an arc covers, 0 to 1. */
const share = (arc: SVGCircleElement | undefined): number => {
  const [covered, around] = (arc?.getAttribute('stroke-dasharray') ?? '').split(' ').map(Number);
  return (covered ?? NaN) / (around ?? NaN);
};

const levels = (...left: number[]) => drawn(...left).map((arc) => arc.dataset['level']);

describe('what an account has left', () => {
  it('is drawn as the part of the circle that is left, the first window outside', () => {
    const [outer, inner] = drawn(0.74, 0.46);
    expect(share(outer)).toBeCloseTo(0.74);
    expect(share(inner)).toBeCloseTo(0.46);
    expect(Number(outer?.getAttribute('r'))).toBeGreaterThan(Number(inner?.getAttribute('r')));
  });

  it('turns amber at a fifth and red at a twentieth, by the percents the words say', () => {
    expect(levels(1, 0.21)).toEqual(['plenty', 'plenty']);
    expect(levels(0.2, 0.06)).toEqual(['low', 'low']);
    expect(levels(0.05, 0)).toEqual(['last', 'last']);
    // 1 - 0.95 is a hair over 0.05.
    expect(levels(1 - 0.95)).toEqual(['last']);
  });

  it('holds two windows and no more, and keeps a reading inside its circle', () => {
    expect(drawn(0.9, 0.8, 0.7)).toHaveLength(2);
    const [over, under] = drawn(1.4, -0.2);
    expect(share(over)).toBe(1);
    expect(share(under)).toBe(0);
  });

  it('is for the eye alone, with the mark in the ink of its line', () => {
    const { container } = render(<QuotaRing agent="claude" arcs={[{ left: 0.5 }]} dimmed />);
    const ring = container.querySelector('.quota-ring');
    expect(ring).toHaveAttribute('aria-hidden', 'true');
    expect(ring).toHaveClass('dimmed');
    expect(container.querySelector('.agent-logo')).not.toHaveClass('tinted');
  });
});
