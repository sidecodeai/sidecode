import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { BreakablePath } from '../src/components/BreakablePath';

const PATH = '~/dev/remote-control/docs';

/** The boxes of a path, each of which a line takes whole. */
const boxes = () => [...document.querySelectorAll('.path-part')];
const names = () => boxes().map((box) => box.textContent);

describe('a path on as many lines as it takes', () => {
  it('has a box for each of its names, with the "/" a line may end after', () => {
    render(<BreakablePath path={PATH} />);
    expect(names()).toEqual(['~/', 'dev/', 'remote-control/', 'docs']);
  });

  it('has one for each name of a path on Windows, with the "\\" behind it', () => {
    render(<BreakablePath path={'C:\\Users\\me\\remote-control'} />);
    expect(names()).toEqual(['C:\\', 'Users\\', 'me\\', 'remote-control']);
  });

  it('is read out as the text it is, and no name as a part of its own', () => {
    const { container } = render(<BreakablePath path={PATH} />);
    expect(container.textContent).toBe(PATH);
    for (const box of boxes()) expect(box).toHaveAttribute('role', 'none');
  });

  it('keeps the blank a name begins with, which a box would fold away', () => {
    render(<BreakablePath path="~/dev/ remote-control/docs" />);
    expect(names()).toEqual(['~/', 'dev/', ' remote-control/', 'docs']);
    const css = readFileSync(join(process.cwd(), 'src/components/ui.css'), 'utf8');
    expect(/\n\.path-part \{([^}]*)\}/.exec(css)?.[1]).toMatch(/white-space: pre-wrap;/);
  });

  it('draws its names another way where it is told how', () => {
    render(<BreakablePath path={PATH} draw={(name) => <b>{name}</b>} />);
    expect([...document.querySelectorAll('.path-part > b')].map((name) => name.textContent)).toEqual(names());
    expect(names()).toEqual(['~/', 'dev/', 'remote-control/', 'docs']);
  });
});
