/** What the card of an approval says and shows, in the parts the README names. */
import { inShort } from '../../../src/features/chat/blocks/patchLines';
import { grantPath, grantPhrase, type Grant } from '../../../src/features/chat/cards/accessAsked';
import { approvalAsk, type ApprovalAsk } from '../../../src/features/chat/cards/approvalAsk';
import type { AskNote } from '../../../src/features/chat/cards/unsaid';
import { andMore } from '../../../src/lib/filesNamed';
import { tildePath } from '../../../src/lib/format';
import { optionLabel } from '../../../src/lib/optionLabel';
import { strings } from '../../../src/strings';
import { words } from '../bothLanguages';
import { sentence, type Sentence } from '../sentences';
import type { Question } from './approval';
import { buttonsOf, some } from './buttons';

/** A part that is undefined is not in the file. */
export type Card = ReturnType<typeof cardOf>;

export function cardOf({ event, who, cwd }: Question) {
  const ask = approvalAsk(event);
  const { kind, reason, command, grants, diff } = ask;
  const folder = ask.cwd ?? cwd;
  return {
    kind,
    lead: reason === null ? undefined : words(() => strings.approvals.wants[kind](who)),
    reason: reason ?? undefined,
    title: reason === null ? titleOf(ask, who) : undefined,
    command: command ?? undefined,
    access: grants?.map(accessSaid),
    inFull: inFullOf(ask),
    change: diff ?? undefined,
    others: ask.others || undefined,
    notes: some(ask.notes.map(noteSaid)),
    fields: some(ask.fields),
    cut: ask.cut || undefined,
    folder: folder === undefined ? undefined : tildePath(folder),
    details: ask.more || undefined,
    buttons: buttonsOf(event, ({ label }) => optionLabel(label)),
  };
}

/** The whole wish in one sentence. A command stands under it, and so do the parts of an access. */
const titleOf = ({ kind, object, others }: ApprovalAsk, who: string): Sentence =>
  sentence(() => {
    if (kind === 'shell') return { template: strings.approvals.runThis(who) };
    const wants = strings.approvals.wants[kind](who);
    if (object === '') return { template: wants };
    return { template: `${wants} ${andMore('{a}', others)}`, parts: { a: { name: object } } };
  });

function inFullOf({ kind, reason, object, full, others, diff }: ApprovalAsk): Sentence | undefined {
  if (diff && others > 0) {
    return sentence(() => ({ template: `${strings.approvals.files(others + 1)} · ${inShort(diff)}` }));
  }
  const isTitled = reason === null;
  // Where the reason is the title, nothing but this line says what the thing is.
  const thing = isTitled || kind === 'shell' ? full : (full ?? object);
  if (!thing) return undefined;
  return sentence(() => ({ template: andMore('{a}', isTitled ? 0 : others), parts: { a: { name: thing } } }));
}

export function accessSaid(grant: Grant): Sentence {
  const path = grantPath(grant);
  return sentence(() => ({
    template: grantPhrase(grant),
    parts: path === '' ? undefined : { a: { name: path } },
  }));
}

const noteSaid = (note: AskNote): { says: Sentence; warning?: true } => ({
  says: sentence(() => ({
    template: strings.approvals.notes[note.says],
    parts: note.says === 'alsoWrites' ? { a: { name: tildePath(note.folder) } } : undefined,
  })),
  warning: note.says === 'inBackground' ? undefined : true,
});
