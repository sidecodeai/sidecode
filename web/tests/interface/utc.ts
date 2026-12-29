/**
 * The cases are asked in UTC, so that a clock face in a file reads the same
 * wherever its writer runs. Whoever needs it imports it before anything else.
 */
process.env.TZ = 'UTC';

if (new Date(2026, 0, 1).getTimezoneOffset() !== 0 || new Date(2026, 6, 1).getTimezoneOffset() !== 0) {
  throw new Error('The interface cases have to be asked in UTC, and this process keeps another time zone.');
}
