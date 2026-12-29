/** The glass a message is written on and the round button at its end, without what a composer does. */
import { createRef } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';
import { ComposerBox } from '../src/components/ComposerBox';
import { DiscButton } from '../src/components/DiscButton';
import { DiscLink } from '../src/components/DiscLink';
import { RoundButton, StopMark } from '../src/components/RoundButton';

describe('the box of a composer', () => {
  const box = (expanded: boolean, more: Partial<Parameters<typeof ComposerBox>[0]> = {}) => (
    <ComposerBox
      expanded={expanded}
      leading={<button type="button">attach</button>}
      field={<textarea aria-label="message" defaultValue="half a sentence" />}
      options={<button type="button">model</button>}
      trailing={<button type="button">send</button>}
      {...more}
    />
  );

  it('keeps the very same field when it grows, with its caret and what is in it', () => {
    const { rerender } = render(box(false));
    const field = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'message' });
    field.focus();
    field.setSelectionRange(5, 6);

    for (const shape of [box(true), box(true, { above: <p>two files</p> }), box(false)]) {
      rerender(shape);
      expect(screen.getByRole('textbox', { name: 'message' })).toBe(field);
      expect(field).toHaveFocus();
      expect([field.selectionStart, field.selectionEnd]).toEqual([5, 6]);
    }
  });

  it('takes no room for what it was not given, and hands out its element', () => {
    const boxRef = createRef<HTMLDivElement>();
    const { container, rerender } = render(box(false, { boxRef, options: undefined }));
    expect(boxRef.current).toBe(container.firstElementChild);
    expect(boxRef.current?.children).toHaveLength(3);
    rerender(box(true, { boxRef, above: <p>two files</p> }));
    expect(boxRef.current).toHaveAttribute('data-expanded');
    expect(boxRef.current?.firstElementChild).toHaveTextContent('two files');
  });
});

describe('the round button', () => {
  it('is named by what it does', async () => {
    const onClick = vi.fn();
    render(
      <RoundButton tone="ink" label="Stop" onClick={onClick}>
        <StopMark />
      </RoundButton>,
    );
    const button = screen.getByRole('button', { name: 'Stop' });
    expect(button).toHaveAttribute('type', 'button');
    expect(button).toHaveClass('ink-glass');
    await userEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('takes no more presses while it is busy, and does not lose the focus', async () => {
    const onClick = vi.fn();
    const button = (busy: boolean) => (
      <RoundButton tone="quiet" label={busy ? 'Stopping' : 'Stop'} busy={busy} onClick={onClick}>
        <StopMark />
      </RoundButton>
    );
    const { container, rerender } = render(button(false));
    const pressed = screen.getByRole('button', { name: 'Stop' });
    await userEvent.click(pressed);
    rerender(button(true));

    expect(pressed).toHaveAccessibleName('Stopping');
    expect(pressed).toHaveAttribute('aria-busy', 'true');
    expect(pressed).toHaveAttribute('aria-disabled', 'true');
    expect(pressed).toHaveFocus();
    expect(container.querySelector('.stop-mark')).toBeNull();
    await userEvent.click(pressed);
    await userEvent.keyboard('{Enter}');
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('sends a form only while it is not busy', async () => {
    const onSubmit = vi.fn((e: { preventDefault: () => void }) => e.preventDefault());
    const form = (busy: boolean) => (
      <form onSubmit={onSubmit}>
        <RoundButton type="submit" tone="ink" label="Send" busy={busy} />
      </form>
    );
    const { rerender } = render(form(true));
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onSubmit).not.toHaveBeenCalled();
    rerender(form(false));
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});

describe('a disc button', () => {
  it('is an icon button of glass', async () => {
    const onClick = vi.fn();
    render(
      <DiscButton label="New session" className="extra" onClick={onClick}>
        <svg />
      </DiscButton>,
    );
    const button = screen.getByRole('button', { name: 'New session' });
    expect(button).toHaveClass('disc-btn', 'glass', 'extra');
    await userEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('is a link where it goes somewhere', () => {
    render(
      <MemoryRouter>
        <DiscLink to="/devices" label="Back to devices" className="extra">
          <svg />
        </DiscLink>
      </MemoryRouter>,
    );
    const link = screen.getByRole('link', { name: 'Back to devices' });
    expect(link).toHaveAttribute('href', '/devices');
    expect(link).toHaveClass('disc-btn', 'glass', 'extra');
  });
});
