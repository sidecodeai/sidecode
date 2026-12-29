/**
 * Display formatters. The ones that carry words read them from the interface
 * language's table, so "3m ago" becomes "3 分钟前"; every number, clock and unit
 * of storage is written the same way in both languages.
 */
import { strings } from '../strings';

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

function shortDate(ts: number): string {
  return new Date(ts).toLocaleDateString(strings.format.dateLocale, {
    month: 'short',
    day: 'numeric',
  });
}

/**
 * How long ago something was, as a sentence tells it: "2h ago", "yesterday". A
 * unit counts once it is full: 59 minutes and 40 seconds are "59m ago".
 */
export function relativeAgo(ts: number, now = Date.now()): string {
  const delta = Math.max(0, now - ts);
  if (delta < MINUTE) return strings.format.justNow;
  if (delta < HOUR) return strings.format.minutesAgo(Math.floor(delta / MINUTE));
  if (delta < DAY) return strings.format.hoursAgo(Math.floor(delta / HOUR));
  if (delta < 2 * DAY) return strings.format.yesterday;
  if (delta < 7 * DAY) return strings.format.daysAgo(Math.floor(delta / DAY));
  return shortDate(ts);
}

/**
 * When a row of a list last moved: "6m", "3h", then "Yesterday", "Mon" and
 * "Dec 3", as a mail client tells it. Days are the calendar's, except that a
 * few hours stay hours across midnight.
 */
export function listTime(ts: number, now = Date.now()): string {
  const delta = now - ts;
  if (delta < 45_000) return strings.format.now;
  if (delta < HOUR) return strings.format.minutes(Math.max(1, Math.floor(delta / MINUTE)));
  const days = Math.round((startOfDay(now) - startOfDay(ts)) / DAY);
  if (days === 0 || delta < 6 * HOUR) return strings.format.hours(Math.floor(delta / HOUR));
  if (days === 1) return strings.list.yesterday;
  if (days < 7) return new Date(ts).toLocaleDateString(strings.format.dateLocale, { weekday: 'short' });
  return shortDate(ts);
}

/** Midnight before a moment, in the reader's own time zone. */
function startOfDay(ts: number): number {
  return new Date(ts).setHours(0, 0, 0, 0);
}

/**
 * "6.4s", "1m 12s", "820ms" — durations inside tool rows and turn timers. A
 * time is rounded first and split up after: 59.6 seconds are a minute, not "60s".
 */
export function duration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return '';
  const millis = Math.round(ms);
  if (millis < 1000) return strings.format.millis(millis);
  const tenths = Math.round(ms / 100);
  if (tenths < 100) return strings.format.seconds((tenths / 10).toFixed(1));
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return strings.format.seconds(String(seconds));
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return strings.format.minutesSeconds(minutes, seconds % 60);
  return strings.format.hoursMinutes(Math.floor(minutes / 60), minutes % 60);
}

/** "0:12" / "9:47" clock used by pairing countdowns and the voice timer. */
export function clock(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

/** "48.2k" token counts. */
export function compactNumber(n: number): string {
  if (!Number.isFinite(n)) return '0';
  if (n < 1000) return String(Math.round(n));
  if (n < 1_000_000) {
    const k = n / 1000;
    return `${k < 100 ? k.toFixed(1) : Math.round(k)}k`;
  }
  return `${(n / 1_000_000).toFixed(1)}M`;
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KiB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MiB`;
  return `${(n / 1024 ** 3).toFixed(1)} GiB`;
}

/** Collapse the home directory to `~` the way the prototype shows paths. */
export function tildePath(path: string, home?: string | null): string {
  if (home && path.startsWith(home)) return `~${path.slice(home.length)}`;
  const unixHome = /^\/(?:home|Users)\/[^/]+/.exec(path);
  if (unixHome) return `~${path.slice(unixHome[0].length)}`;
  return path;
}

/**
 * A path as what leads to the folder it ends in, and that folder: "~/dev/" and
 * "gateway". A path with nothing before its one segment, "~" or "/srv", is all
 * folder.
 */
export function splitFolder(path: string): [head: string, folder: string] {
  const cut = path.replace(/(.)\/+$/, '$1').lastIndexOf('/');
  if (cut <= 0) return ['', path];
  return [path.slice(0, cut + 1), path.slice(cut + 1)];
}

/** Last path segment, used as the short cwd label in the sidebar. */
export function baseName(path: string): string {
  const trimmed = path.replace(/(.)\/+$/, '$1');
  const idx = trimmed.lastIndexOf('/');
  if (idx === -1) return trimmed;
  return trimmed.slice(idx + 1) || '/';
}

export function latency(ms: number | null): string {
  return ms === null || !Number.isFinite(ms) ? '—' : strings.format.latency(Math.round(ms));
}

/** Truncate to a line budget, returning the head and whether it was folded. */
export function foldLines(text: string, maxLines: number): { head: string; folded: boolean; total: number } {
  const lines = text.split('\n');
  if (lines.length <= maxLines) return { head: text, folded: false, total: lines.length };
  return { head: lines.slice(0, maxLines).join('\n'), folded: true, total: lines.length };
}
