/**
 * A24: what the account routes of 3.9 refuse, in words, read from `error.code`
 * so the sentence follows the gateway rather than the status line alone.
 */
import { ApiError } from './api';
import type { Refusal } from './refusal';
import { strings } from '../strings';

/** The fields of a change of password a refusal can be about. */
export type PasswordField = 'current' | 'next';

/** What `POST /api/password` refused. `rules` is what a password has to be on this gateway. */
export function passwordRefusal(err: unknown, rules: string): Refusal<PasswordField> {
  if (!(err instanceof ApiError)) return { text: strings.errors.generic, field: null };
  switch (err.status) {
    case 401:
      return { text: strings.account.wrongCurrentPassword, field: 'current' };
    case 400:
      return { text: rules, field: 'next' };
    case 403:
      return { text: strings.account.notAllowed, field: null };
    default:
      return { text: err.message || strings.errors.generic, field: null };
  }
}

/**
 * `conflict` means two different things on these routes — a taken username on
 * `POST /api/users`, and `admin` refusing to be changed elsewhere — so the
 * caller supplies the sentence for its own route.
 */
export function userErrorText(err: unknown, conflict: string): string {
  if (!(err instanceof ApiError)) return strings.errors.generic;
  switch (err.code) {
    case 'conflict':
      return conflict;
    case 'bad_request':
      return strings.account.rules;
    case 'forbidden':
      return strings.account.notAllowed;
    case 'not_found':
      return strings.account.gone;
    default:
      return err.message || strings.errors.generic;
  }
}
