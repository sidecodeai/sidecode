/**
 * A path in a sentence, "Settings › Connected apps", with each mark kept beside the name before it, so
 * that a line may end in one and never begins with one. It changes how the sentence is drawn and
 * not its words, some of which are frozen (`protocol/PROTOCOL.md` 8.1).
 */
export const keepMarks = (sentence: string): string => sentence.replace(/ ›/g, '\u00a0›');
