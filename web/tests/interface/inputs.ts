/** What an agent gave a tool: the one place where the order of the keys is part of the question. */
const GIVEN = new Set(['input', 'permissions']);

/** The objects a tool was given whose keys are not in alphabetical order, by their paths. */
export function outOfOrder(value: unknown, path = '', given = false): string[] {
  if (typeof value !== 'object' || value === null) return [];
  const keys = Object.keys(value);
  const here = given && !Array.isArray(value) && keys.join() !== [...keys].sort().join() ? [path] : [];
  return [
    ...here,
    ...Object.entries(value).flatMap(([key, member]) => outOfOrder(member, `${path}/${key}`, given || GIVEN.has(key))),
  ];
}
