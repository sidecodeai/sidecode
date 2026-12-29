import { screen } from '@testing-library/react';
import { strings } from '../src/strings';

/** The composer's field, by the name a screen reader gives it, whichever agent the session is with. */
export function composerField(): HTMLTextAreaElement {
  const [before = '', after = ''] = strings.compose.ask('|').split('|');
  return screen.getByLabelText((name) => name.startsWith(before) && name.endsWith(after));
}
