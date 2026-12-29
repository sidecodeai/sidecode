import { afterEach, describe, expect, it } from 'vitest';
import {
  baseName,
  bytes,
  clock,
  compactNumber,
  duration,
  foldLines,
  latency,
  listTime,
  relativeAgo,
  splitFolder,
  tildePath,
} from '../src/lib/format';
import { useSettings } from '../src/stores/settings';

const NOW = 1_700_000_000_000;
const ago = (ms: number): number => NOW - ms;

describe('relative time', () => {
  it('says how long ago something was as a sentence does', () => {
    expect(relativeAgo(ago(30_000), NOW)).toBe('just now');
    expect(relativeAgo(ago(2 * 3_600_000), NOW)).toBe('2h ago');
    expect(relativeAgo(ago(30 * 3_600_000), NOW)).toBe('yesterday');
  });

  it('never rounds up to an hour, a day or a week it has not reached', () => {
    const almost = (ms: number): number => ago(ms - 20_000);
    expect(relativeAgo(almost(3_600_000), NOW)).toBe('59m ago');
    expect(relativeAgo(almost(24 * 3_600_000), NOW)).toBe('23h ago');
    expect(relativeAgo(almost(7 * 24 * 3_600_000), NOW)).toBe('6d ago');
  });
});

describe('the time of a row in a list', () => {
  // A Wednesday afternoon, in whichever zone the tests run.
  const wednesday = (hour: number, minute = 0): number => new Date(2026, 11, 23, hour, minute).getTime();
  const at = (month: number, day: number, hour: number, minute = 0): number =>
    new Date(2026, month - 1, day, hour, minute).getTime();

  afterEach(() => useSettings.setState({ language: 'en' }));

  it('counts minutes and hours, and then names the day', () => {
    const now = wednesday(14);
    const times = [
      now - 30_000,
      wednesday(13, 54),
      wednesday(11),
      at(12, 22, 16),
      at(12, 21, 9),
      at(12, 17, 9),
      at(12, 16, 23),
      at(12, 3, 9),
    ];
    const shown = () => times.map((ts) => listTime(ts, now));
    expect(shown()).toEqual(['now', '6m', '3h', 'Yesterday', 'Mon', 'Thu', 'Dec 16', 'Dec 3']);
    useSettings.setState({ language: 'zh-Hans' });
    expect(shown()).toEqual(['刚刚', '6 分钟', '3 小时', '昨天', '周一', '周四', '12月16日', '12月3日']);
  });

  it('keeps a few hours as hours across midnight', () => {
    expect(listTime(at(12, 22, 23), wednesday(1, 30))).toBe('2h');
    expect(listTime(at(12, 22, 18), wednesday(1, 30))).toBe('Yesterday');
  });

  it('never rounds up to an hour or a day it has not reached', () => {
    expect(listTime(wednesday(14) - 59.9 * 60_000, wednesday(14))).toBe('59m');
    expect(listTime(wednesday(0), wednesday(23, 59))).toBe('23h');
    expect(listTime(wednesday(14) - 50_000, wednesday(14))).toBe('1m');
  });

  it('is now for a clock that runs ahead', () => {
    expect(listTime(wednesday(15), wednesday(14))).toBe('now');
  });
});

describe('duration and clock', () => {
  it('formats tool durations', () => {
    expect(duration(820)).toBe('820ms');
    expect(duration(6_400)).toBe('6.4s');
    expect(duration(38_020)).toBe('38s');
    expect(duration(72_000)).toBe('1m 12s');
    expect(duration(3 * 3_600_000 + 5 * 60_000)).toBe('3h 5m');
  });

  it('goes on to the next unit where rounding fills this one', () => {
    const shown = (...times: number[]): string[] => times.map(duration);
    expect(shown(999.4, 999.6)).toEqual(['999ms', '1.0s']);
    expect(shown(9_940, 9_960)).toEqual(['9.9s', '10s']);
    expect(shown(59_400, 59_500)).toEqual(['59s', '1m 0s']);
    expect(shown(119_400, 119_600)).toEqual(['1m 59s', '2m 0s']);
    expect(shown(3_599_400, 3_599_600)).toEqual(['59m 59s', '1h 0m']);
    expect(shown(4 * 3_600_000 - 400)).toEqual(['4h 0m']);
  });

  it('formats countdown clocks', () => {
    expect(clock(12_000)).toBe('0:12');
    expect(clock(587_000)).toBe('9:47');
    expect(clock(-5)).toBe('0:00');
  });
});

describe('numbers and paths', () => {
  it('compacts token counts the way the session menu shows them', () => {
    expect(compactNumber(940)).toBe('940');
    expect(compactNumber(48_200)).toBe('48.2k');
    expect(compactNumber(203_000)).toBe('203k');
    expect(compactNumber(1_500_000)).toBe('1.5M');
  });

  it('formats byte sizes for attachments', () => {
    expect(bytes(512)).toBe('512 B');
    expect(bytes(6 * 1024 * 1024)).toBe('6.0 MiB');
  });

  it('collapses home directories to a tilde', () => {
    expect(tildePath('/Users/me/dev/gateway')).toBe('~/dev/gateway');
    expect(tildePath('/home/ci/work/api')).toBe('~/work/api');
    expect(tildePath('/opt/tools')).toBe('/opt/tools');
    expect(tildePath('/Users/me/dev', '/Users/me')).toBe('~/dev');
  });

  it('splits a path into what leads to the folder it ends in, and that folder', () => {
    expect(splitFolder('~/dev/remote-control/gateway')).toEqual(['~/dev/remote-control/', 'gateway']);
    expect(splitFolder('~/dev/gateway/')).toEqual(['~/dev/', 'gateway/']);
    expect(splitFolder('~/x')).toEqual(['~/', 'x']);
    expect(splitFolder('/opt/tools')).toEqual(['/opt/', 'tools']);
    // Nothing before the one segment: the path is all folder.
    expect(splitFolder('~')).toEqual(['', '~']);
    expect(splitFolder('/srv')).toEqual(['', '/srv']);
    expect(splitFolder('/')).toEqual(['', '/']);
  });

  it('takes the last path segment for sidebar subtitles', () => {
    expect(baseName('/Users/me/dev/gateway')).toBe('gateway');
    expect(baseName('/Users/me/dev/gateway/')).toBe('gateway');
    expect(baseName('/')).toBe('/');
  });

  it('renders latency or an em dash', () => {
    expect(latency(18)).toBe('18 ms');
    expect(latency(null)).toBe('—');
  });

  it('renders latency in 中文 too', () => {
    useSettings.setState({ language: 'zh-Hans' });
    try {
      expect(latency(42.4)).toBe('42 毫秒');
      expect(latency(null)).toBe('—');
    } finally {
      useSettings.setState({ language: 'en' });
    }
  });
});

describe('foldLines', () => {
  it('leaves short output alone', () => {
    const result = foldLines('a\nb\nc', 20);
    expect(result.folded).toBe(false);
    expect(result.head).toBe('a\nb\nc');
    expect(result.total).toBe(3);
  });

  it('folds beyond the line budget and reports the real total', () => {
    const text = Array.from({ length: 50 }, (_, i) => `line ${i}`).join('\n');
    const result = foldLines(text, 20);
    expect(result.folded).toBe(true);
    expect(result.total).toBe(50);
    expect(result.head.split('\n')).toHaveLength(20);
  });
});
