/**
 * A name as a device reported it, with a line allowed to break after each "-",
 * "_" and "." as well as at its spaces, so "mac-studio-office" wraps between
 * its parts rather than inside one. `<wbr>` adds no text: what is read aloud,
 * copied or searched is the name exactly as it came.
 */
import { Fragment } from 'react';

export function BreakableName({ name }: { name: string }) {
  const parts = name.split(/(?<=[-_.])/);
  return (
    <>
      {parts.map((part, index) => (
        <Fragment key={index}>
          {part}
          {index < parts.length - 1 ? <wbr /> : null}
        </Fragment>
      ))}
    </>
  );
}
