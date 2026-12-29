/** Sentences with things in them, in the parts `fixtures/interface/README.md` names. */
import type { InterfaceLanguage } from '../../src/protocol/types';
import { inBoth, plainSpaces, type InBoth, type Words } from './bothLanguages';

/** A file, a command or a tool that stands in a sentence. */
export interface Thing {
  readonly name: string;
  readonly whole?: string;
  readonly described?: boolean;
}

interface Parts {
  readonly a?: Thing;
  readonly b?: Thing;
  readonly n?: number;
  readonly more?: number;
}

/** A sentence as the app's rules give it, in the language of the interface. */
export interface Said {
  readonly template: string;
  readonly parts?: Parts;
  readonly extras?: readonly { readonly text: string; readonly bad?: boolean }[];
}

/** The same in both languages, which is how the files have it. */
export interface Sentence {
  readonly template: Words;
  readonly parts?: Parts;
  readonly extras?: readonly { readonly text: Words; readonly bad?: true }[];
}

export function sentence(say: () => Said): Sentence {
  const said = inBoth(say);
  const { parts, extras = [] } = said.en;
  if (JSON.stringify(partsOf(parts)) !== JSON.stringify(partsOf(said['zh-Hans'].parts))) {
    throw new Error(`"${said.en.template}" is about other things in Chinese`);
  }
  if (extras.length !== (said['zh-Hans'].extras ?? []).length) {
    throw new Error(`"${said.en.template}" has other extras in Chinese`);
  }
  return {
    template: both(said, ({ template }) => template),
    parts: partsOf(parts),
    extras: extras.length === 0 ? undefined : extras.map(({ bad }, index) => ({
      text: both(said, (one) => one.extras?.[index]?.text ?? ''),
      bad: bad ? true : undefined,
    })),
  };
}

const both = (said: InBoth<Said>, of: (one: Said) => string): Words => ({
  en: plainSpaces(of(said.en)),
  'zh-Hans': plainSpaces(of(said['zh-Hans'])),
});

const partsOf = (parts: Parts | undefined): Parts | undefined =>
  parts && { a: thingOf(parts.a), b: thingOf(parts.b), n: parts.n, more: parts.more };

const thingOf = (thing: Thing | undefined): Thing | undefined =>
  thing && { name: thing.name, whole: thing.whole, described: thing.described ? true : undefined };

/** The sentence with its gaps filled in, and what follows it behind a dot of its own. */
export function filled({ template, parts, extras = [] }: Sentence, language: InterfaceLanguage): string {
  const words = template[language].replace(/\{(a|b|n|more)\}/g, (gap, name: keyof Parts) => {
    const part = parts?.[name];
    return typeof part === 'object' ? part.name : String(part ?? gap);
  });
  return [words, ...extras.map(({ text }) => text[language])].join(' · ');
}

/** The sentence, held to what the app draws: filled in, it is that letter for letter. */
export function asDrawn(said: Sentence, drawn: Words): Sentence {
  for (const language of ['en', 'zh-Hans'] as const) {
    const words = filled(said, language);
    if (words !== drawn[language]) throw new Error(`The parts say "${words}" and the app draws "${drawn[language]}"`);
  }
  return said;
}
