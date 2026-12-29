/**
 * Markdown renderer. Loaded lazily by `markdownRenderer.ts` so the highlighter
 * and the remark/rehype pipeline stay out of the initial bundle.
 */
import {
  createContext,
  useContext,
  useMemo,
  type ComponentProps,
  type CSSProperties,
  type ReactElement,
  type ReactNode,
} from 'react';
import ReactMarkdown, { type Components, type ExtraProps } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeHighlight from 'rehype-highlight';
import { remarkChinese, withChineseEmphasis } from './chineseMarkdown';
import { CodeFence } from './CodeFence';
import { FileButton } from './FileButton';
import { filePath, filePathsIn } from './filePath';
import { shortPath } from './shortPath';
import './syntax.css';

/** Every file the text names, so that two of one name are told apart. */
const FilesContext = createContext<readonly string[]>([]);

function textOf(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (typeof node === 'object' && node !== null && 'props' in node) {
    return textOf((node.props as { children?: ReactNode }).children);
  }
  return '';
}

/** The fence's own `<code>`, which is not a piece of code in a sentence. */
function Pre({ node, children }: ComponentProps<'pre'> & ExtraProps) {
  const fence = node?.children[0];
  const meta = fence?.type === 'element' ? (fence.data as { meta?: string } | undefined)?.meta : undefined;
  const { className = '', children: code } = (children as ReactElement<{ className?: string; children?: ReactNode }>).props;
  const info = /(?:^|\s)language-(\S+)/.exec(className)?.[1] ?? '';
  return (
    <CodeFence info={info} meta={meta ?? undefined} source={textOf(code)}>
      <code className={className}>{code}</code>
    </CodeFence>
  );
}

function InlineCode({ children, className }: ComponentProps<'code'>) {
  const text = textOf(children);
  if (filePath(text)) return <File path={text} className={className} />;
  return <code className={className}>{children}</code>;
}

function File({ path: written, className }: { path: string; className?: string }) {
  const files = useContext(FilesContext);
  const { path, line } = filePath(written) ?? { path: written, line: '' };
  return <FileButton path={written} name={shortPath(path, files) + line} className={className} />;
}

/** A link to a file is that file: it is on the agent's computer, and no address leads to it. */
function Link({ children, href = '' }: ComponentProps<'a'>) {
  const target = fileAt(href);
  if (target !== null) {
    const words = textOf(children);
    return (
      <>
        {target.endsWith(words) || filePath(words) ? null : <>{children} </>}
        <File path={target} />
      </>
    );
  }
  return (
    <a href={href} target="_blank" rel="noreferrer noopener">
      {children}
    </a>
  );
}

/** A picture is a file like any other. One that is elsewhere is its description: nothing here loads it. */
function Picture({ src, alt = '' }: ComponentProps<'img'>) {
  const target = typeof src === 'string' ? fileAt(src) : null;
  return target === null ? <>{alt}</> : <File path={target} />;
}

/** The file an address in the text means, or nothing where it is an address. */
function fileAt(address: string): string | null {
  if (/^(?:[a-z][a-z\d+.-]*:|\/\/|#)/i.test(address)) return null;
  const target = decoded(address);
  return namesFile(target) ? target : null;
}

/** A space ends a path in a sentence; in an address it was encoded, so it is part of a name. */
const namesFile = (target: string): boolean => filePath(target.replace(/ /g, '_')) !== null;

function decoded(href: string): string {
  try {
    return decodeURI(href);
  } catch {
    return href;
  }
}

function Table({ children }: ComponentProps<'table'>) {
  return (
    <div className="md-table squircle scroll-thin">
      <table>{children}</table>
    </div>
  );
}

/** Says how many digits its last number has: a stylesheet cannot count them (`markdown.css`). */
function NumberedList({ node, ...list }: ComponentProps<'ol'> & ExtraProps) {
  const items = node?.children.filter((child) => child.type === 'element').length ?? 0;
  const digits = String((list.start ?? 1) + items - 1).length;
  return <ol {...list} style={digits > 1 ? ({ '--digits': digits } as CSSProperties) : undefined} />;
}

// One object for good: a renderer that is new each time draws everything it
// drew before anew, on every word of a reply that is still arriving.
const COMPONENTS: Components = {
  pre: Pre,
  code: InlineCode,
  a: Link,
  img: Picture,
  table: Table,
  ol: NumberedList,
};

export default function Markdown({ text }: { text: string }) {
  const files = useMemo(() => filePathsIn(text), [text]);
  return (
    <div className="md">
      <FilesContext value={files}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkChinese]}
          // detect:false — auto-detection re-runs highlight.js over its whole
          // language set on every re-render of a streaming message.
          rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
          components={COMPONENTS}
        >
          {withChineseEmphasis(text)}
        </ReactMarkdown>
      </FilesContext>
    </div>
  );
}
