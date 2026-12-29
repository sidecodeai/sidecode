/**
 * Holds a value to the protocol's own JSON schemas (`protocol/schema/`), so
 * that what the mock makes up as it goes is what a device may send. It knows
 * the keywords those files use and throws at any other, rather than take a rule
 * it cannot read for met.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { FIXTURE_ROOT } from './fixtures';

type Schema = Readonly<Record<string, unknown>>;

/** A schema, and the file that its references start from. */
interface Rule {
  schema: Schema | boolean;
  file: string;
}

type Check = (value: unknown, wanted: unknown, schema: Schema, file: string) => boolean;

const files = new Map<string, Schema>();

function read(file: string): Schema {
  const known = files.get(file);
  if (known) return known;
  const schema = JSON.parse(readFileSync(join(FIXTURE_ROOT, '..', 'schema', file), 'utf8')) as Schema;
  files.set(file, schema);
  return schema;
}

function referred(ref: string, from: string): Rule {
  const [name = '', path = ''] = ref.split('#');
  const file = name || from;
  const keys = path.split('/').filter(Boolean);
  return { file, schema: keys.reduce((node, key) => node[key] as Schema, read(file)) };
}

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const TYPES: Readonly<Record<string, (value: unknown) => boolean>> = {
  object: isObject,
  array: Array.isArray,
  string: (value) => typeof value === 'string',
  number: (value) => typeof value === 'number',
  integer: Number.isInteger,
  boolean: (value) => typeof value === 'boolean',
  null: (value) => value === null,
};

const list = (wanted: unknown): Schema[] => wanted as Schema[];

/** A rule about one type of value, which any other type meets. */
const forText = (holds: (text: string, wanted: unknown) => boolean): Check => (value, wanted) =>
  typeof value !== 'string' || holds(value, wanted);
const forNumbers = (holds: (number: number, wanted: number) => boolean): Check => (value, wanted) =>
  typeof value !== 'number' || holds(value, wanted as number);
const forLists =
  (holds: (items: unknown[], wanted: unknown, file: string) => boolean): Check =>
  (value, wanted, _, file) =>
    !Array.isArray(value) || holds(value, wanted, file);

const CHECKS: Readonly<Record<string, Check>> = {
  // The mock's ids can be read, where a device makes up UUIDs.
  $ref: (value, wanted, _, file) =>
    String(wanted).endsWith('/Uuid')
      ? typeof value === 'string' && value !== ''
      : meets(value, referred(String(wanted), file)),
  allOf: (value, wanted, _, file) => list(wanted).every((schema) => meets(value, { schema, file })),
  anyOf: (value, wanted, _, file) => list(wanted).some((schema) => meets(value, { schema, file })),
  oneOf: (value, wanted, _, file) => list(wanted).filter((schema) => meets(value, { schema, file })).length === 1,
  not: (value, wanted, _, file) => !meets(value, { schema: wanted as Schema, file }),
  if: (value, wanted, schema, file) =>
    !meets(value, { schema: wanted as Schema, file }) || meets(value, { schema: (schema.then ?? true) as Schema, file }),
  type: (value, wanted) => [wanted].flat().some((name) => TYPES[String(name)]?.(value)),
  enum: (value, wanted) => (wanted as unknown[]).includes(value),
  const: (value, wanted) => value === wanted,
  minLength: forText((text, wanted) => text.length >= Number(wanted)),
  maxLength: forText((text, wanted) => text.length <= Number(wanted)),
  pattern: forText((text, wanted) => new RegExp(String(wanted), 'u').test(text)),
  minimum: forNumbers((number, wanted) => number >= wanted),
  maximum: forNumbers((number, wanted) => number <= wanted),
  minItems: forLists((items, wanted) => items.length >= Number(wanted)),
  maxItems: forLists((items, wanted) => items.length <= Number(wanted)),
  uniqueItems: forLists((items) => new Set(items.map((item) => JSON.stringify(item))).size === items.length),
  items: forLists((items, schema, file) => items.every((item) => meets(item, { schema: schema as Schema, file }))),
  contains: forLists((items, schema, file) => items.some((item) => meets(item, { schema: schema as Schema, file }))),
  required: (value, wanted) => !isObject(value) || (wanted as string[]).every((key) => key in value),
  properties: (value, wanted, _, file) =>
    !isObject(value) ||
    Object.entries(wanted as Record<string, Schema>).every(
      ([key, schema]) => value[key] === undefined || meets(value[key], { schema, file }),
    ),
  additionalProperties: (value, wanted, schema, file) =>
    !isObject(value) ||
    Object.keys(value)
      .filter((key) => !(key in ((schema.properties ?? {}) as object)))
      .every((key) => meets(value[key], { schema: wanted as Schema, file })),
};

/** What says something about a schema and asks nothing of a value. `then` is read with its `if`. */
const NOTES: ReadonlySet<string> = new Set(['$schema', '$id', '$defs', 'title', 'description', 'examples', 'then']);

function meets(value: unknown, { schema, file }: Rule): boolean {
  if (typeof schema === 'boolean') return schema;
  return Object.entries(schema).every(([keyword, wanted]) => {
    if (NOTES.has(keyword)) return true;
    const check = CHECKS[keyword];
    if (!check) throw new Error(`${file} uses ${keyword}, which this check cannot read`);
    return check(value, wanted, schema, file);
  });
}

/** Whether a value is an event a device may send. */
export const isEvent = (value: unknown): boolean => meets(value, { schema: read('events.json'), file: 'events.json' });
