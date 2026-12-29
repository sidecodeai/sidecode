import { describe, expect, it } from 'vitest';
import { isLongPlan, planTitle, startsWithTitle } from '../src/features/chat/cards/planText';
import type { ApprovalEvent } from '../src/protocol/types';

const titled = (title: string): string => planTitle({ title } as ApprovalEvent);

describe('the title of a plan', () => {
  it('is what the device wrote after its own words', () => {
    expect(titled('Plan ready: Add retries')).toBe('Add retries');
    expect(titled('Plan ready')).toBe('');
    expect(titled('Add retries')).toBe('Add retries');
  });

  it('is not said twice when the plan opens with it', () => {
    expect(startsWithTitle('\n# Add retries\n\n- wrap the client\n', 'Add retries')).toBe(true);
    expect(startsWithTitle('---\n**Goal** keep it up', 'Goal** keep it up')).toBe(true);
    expect(startsWithTitle(`# ${'long '.repeat(30)}`, 'long '.repeat(16))).toBe(true);
    expect(startsWithTitle('Wrap the client', 'Add retries')).toBe(false);
    expect(startsWithTitle('anything', '')).toBe(true);
  });
});

describe('a long plan', () => {
  it('is one with many lines, or with lines that wrap into many', () => {
    expect(isLongPlan('one\ntwo\n')).toBe(false);
    expect(isLongPlan(Array.from({ length: 15 }, () => 'x').join('\n'))).toBe(true);
    expect(isLongPlan('word '.repeat(400))).toBe(true);
    expect(isLongPlan('word '.repeat(100))).toBe(false);
  });

  it('counts a Chinese letter as two', () => {
    const words = '把重试接到网关的客户端上'.repeat(60);
    expect(words.length).toBeLessThan(96 * 14);
    expect(isLongPlan(words)).toBe(true);
  });
});
