/**
 * What draws Markdown: a chunk of its own, close to half the size of what the
 * app starts with, fetched as soon as somebody is signed in (`App.tsx`). If the
 * first reply had to ask for it, it would come after the reply, whose raw text
 * would stand there until it did.
 */
import { lazy, type ComponentType } from 'react';
import { create } from 'zustand';
import { fetchAhead } from '../../stores/staleBuild';

interface MarkdownRenderer {
  /**
   * The lazy part until its chunk is here, and from then on the component
   * itself: React shows a lazy part's stand-in even when the chunk is here
   * already, and once it does, for 300 ms at the least.
   */
  Markdown: ComponentType<{ text: string }>;
}

export const useMarkdownRenderer = create<MarkdownRenderer>(() => ({ Markdown: lazy(load) }));

async function load() {
  const chunk = await import('./Markdown');
  useMarkdownRenderer.setState({ Markdown: chunk.default });
  return chunk;
}

/** Fetches the renderer before there is anything to draw with it. */
export const fetchMarkdownAhead = (): Promise<void> => fetchAhead(load);
