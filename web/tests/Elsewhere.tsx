/** Any page but the one under test, with the ways on from it that a test takes. */
import { useNavigate } from 'react-router';

export function Elsewhere() {
  const navigate = useNavigate();
  return (
    <>
      <button onClick={() => navigate(-1)}>Back</button>
      <button onClick={() => navigate('/sessions/new?device=dev-ci')}>Start another</button>
    </>
  );
}
