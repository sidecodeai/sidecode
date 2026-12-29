/**
 * The button on a bubble's corner that copies all of it (`docs/DESIGN.md`
 * § "The timeline"): a reply as its Markdown was written, a message of the
 * person's or of another agent as it reads.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AgentMessageRow } from '../src/features/chat/blocks/AgentMessageRow';
import { Reply } from '../src/features/chat/blocks/Reply';
import { UserMessageRow } from '../src/features/chat/blocks/UserMessageRow';
import { copyText } from '../src/lib/clipboard';
import { en } from '../src/strings';
import type { UserMessageEvent } from '../src/protocol/types';

vi.mock('../src/lib/clipboard', () => ({ copyText: vi.fn(() => Promise.resolve()) }));

beforeEach(() => vi.mocked(copyText).mockClear());
afterEach(cleanup);

const said = (over: Partial<UserMessageEvent>): UserMessageEvent => ({
  seq: 1,
  ts: 1,
  kind: 'user_message',
  block_id: 'blk-1',
  text: '',
  source: 'remote',
  ...over,
});

describe('the button that copies a whole bubble', () => {
  it('copies every paragraph, list and code block of a reply, as it was written', async () => {
    const text = 'First **paragraph**.\n\n- one\n- two\n\n```sh\nnpm test\n```\n\nLast.';
    render(<Reply text={text} />);
    await userEvent.click(screen.getByRole('button', { name: en.chat.copyReply }));
    expect(copyText).toHaveBeenCalledWith(text);
    expect(await screen.findByRole('button', { name: en.steps.copied })).toBeInTheDocument();
  });

  it('copies what the person said, and what another agent said', async () => {
    render(<UserMessageRow event={said({ text: 'Run it\n\nand tell me' })} />);
    await userEvent.click(screen.getByRole('button', { name: en.chat.copyMessage }));
    expect(copyText).toHaveBeenLastCalledWith('Run it\n\nand tell me');
    cleanup();
    render(<AgentMessageRow event={said({ text: 'Recon complete.' })} />);
    await userEvent.click(screen.getByRole('button', { name: en.chat.copyMessage }));
    expect(copyText).toHaveBeenLastCalledWith('Recon complete.');
  });

  it('is not on a message that is only files, nor on an empty reply', () => {
    render(
      <UserMessageRow
        event={said({ attachments: [{ name: 'a.png', mime: 'image/png', size: 1 }] })}
      />,
    );
    render(<Reply text="" />);
    expect(screen.queryByRole('button')).toBeNull();
  });
});
