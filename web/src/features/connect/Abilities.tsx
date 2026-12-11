/**
 * A71: what a connected app will be able to do, M4 over M5–M8 as a list the
 * sentence names. The connection page and Settings' Create access token say
 * the same words (PROTOCOL.md 8.1).
 */
import { useId } from 'react';
import { Check } from 'lucide-react';
import { strings } from '../../strings';
import './abilities.css';

export function Abilities() {
  const s = strings.connect;
  const ableId = useId();
  return (
    <>
      <p id={ableId}>{s.ableTo}</p>
      <ul className="connect-abilities" aria-labelledby={ableId}>
        {[s.see, s.start, s.answer, s.stop].map((ability) => (
          <li key={ability}>
            <Check size={16} aria-hidden />
            <span>{ability}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
