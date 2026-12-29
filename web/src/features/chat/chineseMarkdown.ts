/**
 * What Markdown does not know about Chinese, which writes no spaces.
 *
 * Asterisks with a punctuation mark on one side and a letter on the other can
 * open emphasis or close it, but not both: which of the two depends on the side
 * the letter is on. So the lead-in agents are fond of, "**原因：**两个测试…", never
 * closes, and shows its asterisks instead. A character that is neither a mark
 * nor a letter, put between the mark and the asterisks, lifts the rule; the tree
 * loses it again before anything is drawn.
 */

/** One of the code points Unicode keeps for a program's own use, so no text has it. */
const JOINER = '\ufdd0';

const MARK = /[\p{P}\p{S}]/u;
const LETTER = /[^\s\p{P}\p{S}]/u;
const CHINESE = /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]/;

/** Emphasis and strikethrough, and before them what a backslash makes plain characters of. */
const MARKERS = /\\[\\*~]|\*{1,3}|~~/g;

export function withChineseEmphasis(text: string): string {
  return text.replace(MARKERS, (marker, at: number) => {
    const before = text.charAt(at - 1);
    const after = text.charAt(at + marker.length);
    if (marker.startsWith('\\') || !CHINESE.test(before + after)) return marker;
    if (MARK.test(before) && LETTER.test(after)) return JOINER + marker;
    if (LETTER.test(before) && MARK.test(after)) return marker + JOINER;
    return marker;
  });
}

/** As much of a Markdown tree's node as is looked at here. */
interface Node {
  type: string;
  value?: string;
  url?: string;
  children?: Node[];
  data?: { hProperties?: Record<string, unknown> };
}

/** The class of a piece of code behind a mark that leaves half its own width empty (`markdown.css`). */
const AFTER_MARK = 'after-mark';

const WIDE_MARK = /[，。、；：！？）】》」』〉〕]$/;

/** Takes the joiners out, and marks the code that can move up to the wide mark before it. */
export function remarkChinese() {
  return (tree: Node): void => visit(tree);
}

function visit({ children = [] }: Node): void {
  children.forEach((node, index) => {
    if (node.value !== undefined) node.value = node.value.replaceAll(JOINER, '');
    if (node.url !== undefined) node.url = node.url.replaceAll(JOINER, '');
    if (node.type === 'inlineCode' && WIDE_MARK.test(lastWords(children[index - 1]))) {
      node.data = { ...node.data, hProperties: { className: AFTER_MARK } };
    }
    visit(node);
  });
}

const lastWords = (node: Node | undefined): string =>
  node?.type === 'text' ? (node.value ?? '') : node?.children ? lastWords(node.children.at(-1)) : '';
