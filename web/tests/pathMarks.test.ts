import { describe, expect, it } from 'vitest';
import { keepMarks } from '../src/lib/pathMarks';

/** A path keeps its marks beside the name before them, so that no line begins with one. */
describe('keepMarks', () => {
  it('ties every mark to the name before it', () => {
    expect(keepMarks('open Settings › General › Desktop pet.')).toBe('open Settings\u00a0› General\u00a0› Desktop pet.');
  });

  it('leaves a mark without a space, and a sentence without a mark, as they are', () => {
    expect(keepMarks('打开“设置”›“通用”。')).toBe('打开“设置”›“通用”。');
    expect(keepMarks('Nothing is sent.')).toBe('Nothing is sent.');
  });
});
