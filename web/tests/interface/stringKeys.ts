import type { InBoth } from './bothLanguages';

export type Argument = string | number;
export type Leaf = string | ((...args: Argument[]) => string);

/** A part of a language's table. A list is one too: its keys are the places in it, from 0. */
export interface Group {
  readonly [key: string]: Leaf | Group;
}

/** Every key under a group, by its path, with what each table has there. */
export function keysIn(en: Group, chinese: Group, path = ''): [name: string, leaves: InBoth<Leaf>][] {
  const alone = Object.keys(chinese).filter((key) => !(key in en));
  if (alone.length > 0) throw new Error(`Only the Chinese table has ${path}${alone.join()}`);
  return Object.entries(en).flatMap(([key, value]) => {
    const name = `${path}${key}`;
    const other = chinese[key];
    if (typeof value !== typeof other) throw new Error(`${name} is not the same kind of thing in both tables`);
    if (typeof value === 'object') return keysIn(value, other as Group, `${name}.`);
    return [[name, { en: value, 'zh-Hans': other as Leaf }]];
  });
}
