/**
 * Dates in the interface language's own locale, so 中文 reads 2027年1月15日
 * where English reads January 15, 2027. The locale is read when the value is
 * drawn, never at import, so it follows the language the way every sentence
 * does.
 */
import { strings } from '../strings';

const locale = (): string => strings.format.dateLocale;

/** A protocol timestamp, in milliseconds, as a long date in the viewer's time zone. */
export const formatTimestamp = (ms: number): string =>
  new Intl.DateTimeFormat(locale(), { dateStyle: 'long' }).format(new Date(ms));
