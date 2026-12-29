import { phrase } from '../../../components/HintRow';
import { grantPath, grantPhrase, type Grant } from './accessAsked';
import { VisiblePath } from './VisibleText';

/** The access an agent asks for: all of it or none is granted, so it is one list and not a choice. */
export function AccessList({ grants }: { grants: readonly Grant[] }) {
  return (
    <ul className="ask-grants squircle">
      {grants.map((grant, index) => (
        <li key={index}>{phrase(grantPhrase(grant), { a: <VisiblePath path={grantPath(grant)} /> })}</li>
      ))}
    </ul>
  );
}
