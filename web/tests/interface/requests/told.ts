/** The line the card of an approval closes to once it is settled. */
import { grantWords } from '../../../src/features/chat/cards/accessAsked';
import { approvalAsk, type ApprovalAsk } from '../../../src/features/chat/cards/approvalAsk';
import { approvalEnding, endingWords, namesChoice } from '../../../src/features/chat/cards/ending';
import { andMore } from '../../../src/lib/filesNamed';
import { optionLabel } from '../../../src/lib/optionLabel';
import type { ApprovalEvent } from '../../../src/protocol/types';
import { strings } from '../../../src/strings';
import { words } from '../bothLanguages';
import { sentence, type Sentence } from '../sentences';

export type Told = NonNullable<ReturnType<typeof toldOf>>;

export function toldOf(event: ApprovalEvent) {
  if (event.status === 'pending') return undefined;
  const ended = approvalEnding(event);
  const { ending, choice } = ended;
  return {
    ending,
    how: words(() => endingWords(ending)),
    what: whatWasAsked(approvalAsk(event)),
    choice: choice && namesChoice(ended) ? words(() => optionLabel(choice.label)) : undefined,
  };
}

const whatWasAsked = ({ kind, object, others, grants }: ApprovalAsk): Sentence =>
  sentence(() => {
    const asked = strings.approvals.asked[kind];
    // An access has as many paths as it has parts, too many for the gaps of a sentence.
    if (kind === 'access') return { template: asked.replace('{a}', () => accessWords(grants)) };
    if (!asked.includes('{a}')) return { template: asked };
    return { template: asked.replace('{a}', () => andMore('{a}', others)), parts: { a: { name: object } } };
  });

const accessWords = (grants: ApprovalAsk['grants']): string =>
  grants?.map(grantWords).join(strings.approvals.separator) ?? strings.approvals.access.more;
