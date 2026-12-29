import { memo } from 'react';
import { ChunkBoundary } from '../../components/ChunkBoundary';
import { useMarkdownRenderer } from './markdownRenderer';
import './markdown.css';

/**
 * Renders Markdown. Until the renderer is here the text stands in for itself,
 * out of sight for the first moment (`markdown.css`), and it is what stays if
 * the renderer never comes, so a tab older than the server still reads.
 */
export const MarkdownText = memo(function MarkdownText({ text }: { text: string }) {
  const Markdown = useMarkdownRenderer((s) => s.Markdown);
  return (
    <ChunkBoundary
      loading={<div className="md md-plain waiting">{text}</div>}
      failed={<div className="md md-plain">{text}</div>}
    >
      <Markdown text={text} />
    </ChunkBoundary>
  );
});
