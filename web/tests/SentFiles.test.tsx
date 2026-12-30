import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { UserMessageRow } from '../src/features/chat/blocks/UserMessageRow';
import type { Attachment, UserMessageEvent } from '../src/protocol/types';

const message = (attachments: Attachment[]): UserMessageEvent => ({
  seq: 1,
  ts: 1,
  kind: 'user_message',
  block_id: 'req-1',
  text: 'look at this',
  source: 'remote',
  attachments,
});

const files = (count: number): Attachment[] =>
  Array.from({ length: count }, (_, index) => ({
    name: `photo-${index + 1}.jpg`,
    mime: 'image/jpeg',
    size: (index + 1) * 1024 * 1024,
  }));

const lines = () => screen.getAllByRole('listitem').map((line) => line.textContent);

describe('the files of a message that was sent', () => {
  it('stand under its words, each with its name and its size', () => {
    render(<UserMessageRow event={message(files(2))} />);
    expect(lines()).toEqual(['photo-1.jpg1.0 MiB', 'photo-2.jpg2.0 MiB']);
  });

  it('are the same while the message is on its way', () => {
    const event = message(files(1));
    render(<UserMessageRow event={event} pending={{ id: 'req-1', text: event.text, attachments: [], at: 1 }} />);
    expect(lines()).toEqual(['photo-1.jpg1.0 MiB']);
  });

  it('take five lines at most, the last of which counts the rest', () => {
    const { unmount } = render(<UserMessageRow event={message(files(5))} />);
    expect(lines()).toHaveLength(5);
    expect(lines().at(-1)).toBe('photo-5.jpg5.0 MiB');
    unmount();
    render(<UserMessageRow event={message(files(100))} />);
    expect(lines()).toHaveLength(5);
    expect(lines().at(-1)).toBe('+96');
  });

  it('are no list where there are none', () => {
    render(<UserMessageRow event={message([])} />);
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });
});
