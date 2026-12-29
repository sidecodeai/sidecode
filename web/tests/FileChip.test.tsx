import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { FileChip } from '../src/components/FileChip';

describe('a file in a line of text', () => {
  it('is read as its name alone: the badge is a picture of the extension', () => {
    const { container } = render(
      <button type="button">
        <FileChip name="conftest.py" />
      </button>,
    );
    expect(container.querySelector('button')).toHaveAccessibleName('conftest.py');
    expect(container.querySelector('.file-badge')).toHaveTextContent('PY');
    expect(container.querySelector('.file-chip')).toHaveAttribute('data-tone', 'link');
  });

  it('is quiet in a heading, and sets a badge of three characters smaller', () => {
    const { container } = render(<FileChip name="compose.yml" tone="quiet" />);
    expect(container.querySelector('.file-chip')).toHaveAttribute('data-tone', 'quiet');
    expect(container.querySelector('.file-badge')).toHaveAttribute('data-long');
  });
});
