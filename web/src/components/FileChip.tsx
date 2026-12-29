import type { ReactNode } from 'react';
import { fileBadge } from '../lib/fileBadge';
import './fileChip.css';

interface Props {
  name: string;
  /** `quiet` is for a heading, where the name is what the block is about rather than a way to it. */
  tone?: 'link' | 'quiet';
  /** The name as it is drawn, where that is more than its letters. */
  children?: ReactNode;
}

/** A file in a line of text: a small badge for its kind and its name. */
export function FileChip({ name, tone = 'link', children = name }: Props) {
  const badge = fileBadge(name);
  return (
    <span className="file-chip" data-tone={tone}>
      <span className="file-badge" data-long={badge.length > 2 || undefined} aria-hidden>
        {badge}
      </span>
      <span className="file-name">{children}</span>
    </span>
  );
}
