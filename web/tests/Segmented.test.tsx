/** A few choices side by side: Settings' language and level of detail, a new user's role, the gateway to sign in to. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Segmented } from '../src/components/Segmented';

const ui = readFileSync(join(process.cwd(), 'src', 'components', 'ui.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

/** What a rule says, by the end of its selector. */
const rule = (selector: string): string => ui.split(`${selector} {`)[1]?.split('}')[0] ?? '';

const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'zh', label: '中文' },
];

function Language() {
  const [language, setLanguage] = useState('en');
  return <Segmented ariaLabel="Language" value={language} options={LANGUAGES} onChange={setLanguage} />;
}

describe('a segmented control', () => {
  it('says which of its choices is chosen, and chooses another', async () => {
    const user = userEvent.setup();
    render(<Language />);
    expect(screen.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: '中文' }));
    expect(screen.getByRole('button', { name: '中文' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('gives each choice the room of its bold words, chosen or not, so that choosing moves nothing', () => {
    render(<Language />);
    for (const { label } of LANGUAGES) {
      const choice = screen.getByRole('button', { name: label });
      expect(choice).toHaveAttribute('data-label', label);
      // The copy that holds the room is no part of the page: it is neither read out nor copied.
      expect(choice.textContent).toBe(label);
    }

    const copy = rule('.segmented > button::before');
    expect(copy).toMatch(/content: attr\(data-label\);/);
    expect(copy).toMatch(/height: 0;/);
    expect(copy).toMatch(/visibility: hidden;/);
    const weight = /font-weight: (\d+);/;
    const chosen = rule(".segmented > button:is([aria-pressed='true'], [aria-selected='true']):hover:not(:disabled)");
    expect(weight.exec(copy)?.[1]).toBe(weight.exec(chosen)?.[1]);
    // One over the other: side by side they would take twice the room.
    expect(rule('\n.segmented > button')).toMatch(/flex-direction: column;/);
  });
});
