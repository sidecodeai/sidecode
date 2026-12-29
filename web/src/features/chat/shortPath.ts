const SLASHES = /[\\/]/;

/**
 * What a file is called among others: its own name, or with as many of its
 * folders before it as it takes to tell it from another file of that name.
 */
export function shortPath(path: string, among: Iterable<string>): string {
  const parts = path.split(SLASHES);
  const others = [...among].filter((other) => other !== path).map((other) => other.split(SLASHES));
  for (let depth = 1; depth < parts.length; depth += 1) {
    const tail = parts.slice(-depth).join('/');
    if (others.every((other) => other.slice(-depth).join('/') !== tail)) return tail;
  }
  return path;
}
