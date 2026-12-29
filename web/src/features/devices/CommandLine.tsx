/**
 * A command to run on a host, in parts that a line keeps whole. It breaks at its
 * spaces and after the slashes of an address, never after a hyphen, where a
 * browser would, so an option or a pairing code is not read as two words; and
 * inside a part only where that part alone is wider than the line. The parts add
 * no text: what is selected and copied is the command.
 */
const PARTS = /\s+|[^\s/]*\/+|[^\s/]+/g;

export function CommandLine({ command }: { command: string }) {
  return (
    <code className="command-line">
      {command.match(PARTS)?.map((part, index) => (part.trim() ? <span key={index}>{part}</span> : part))}
    </code>
  );
}
