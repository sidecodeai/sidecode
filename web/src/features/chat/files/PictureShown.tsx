import { useLayoutEffect, useRef, useState } from 'react';
import { strings } from '../../../strings';

interface Props {
  bytes: Uint8Array<ArrayBuffer>;
  mime: string;
  name: string;
}

/** A picture as wide as the dialog at most; a press shows it as large as it is, and another all of it. */
export function PictureShown({ bytes, mime, name }: Props) {
  const picture = useRef<HTMLImageElement>(null);
  const [actual, setActual] = useState(false);
  const [broken, setBroken] = useState(false);

  useLayoutEffect(() => {
    const address = URL.createObjectURL(new Blob([bytes], { type: mime }));
    if (picture.current) picture.current.src = address;
    return () => URL.revokeObjectURL(address);
  }, [bytes, mime]);

  if (broken) return <p className="hint">{strings.files.failed}</p>;
  return (
    <button
      type="button"
      className="file-picture scroll-thin"
      data-actual={actual || undefined}
      aria-label={actual ? strings.files.wholePicture : strings.files.actualSize}
      onClick={() => setActual(!actual)}
    >
      <img ref={picture} alt={name} onError={() => setBroken(true)} />
    </button>
  );
}
