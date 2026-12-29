import { useEffect, useRef } from 'react';
import { ArrowLeft } from 'lucide-react';
import { useNavigate } from 'react-router';
import { DiscButton } from '../../../components/DiscButton';
import { Loading } from '../../../components/Loading';
import { useDevices } from '../../../stores/devices';
import { useDictationJobs } from '../../../stores/dictationJobs';
import { useDrafts } from '../../../stores/drafts';
import { NEW_SESSION, useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import { Sidebar } from '../../chat/Sidebar';
import { NoComputer } from './NoComputer';
import { StartForm } from './StartForm';
import { useStartDevice } from './useStartDevice';
import './start.css';

/**
 * `/sessions/new` (`docs/DESIGN.md` § "The new session page"): beside the list
 * of sessions, one sentence that says where the next one starts, the agents to
 * choose from, and a composer for its first message.
 */
export function NewSessionPage() {
  useOpenPage();
  const navigate = useNavigate();
  const loaded = useDevices((s) => s.loaded);
  const { online, device } = useStartDevice();
  const field = useRef<HTMLTextAreaElement>(null);

  return (
    <div className="start-layout">
      <Sidebar
        activeKey={null}
        deviceId={device?.device_id ?? null}
        onNewSession={() => field.current?.focus()}
      />
      <main className="start-main scroll-thin">
        <DiscButton
          className="start-back"
          label={strings.nav.backToSessions}
          onClick={() => navigate('/sessions')}
        >
          <ArrowLeft aria-hidden />
        </DiscButton>
        <div className="start-block">
          <h1>{strings.start.title}</h1>
          {device !== null ? (
            <StartForm device={device} online={online} fieldRef={field} />
          ) : loaded ? (
            <NoComputer />
          ) : (
            <Loading />
          )}
        </div>
      </main>
    </div>
  );
}

/**
 * Lets a start take this page to its session. A page left with nothing written
 * on it is opened anew the next time; one with a draft, or with dictated words
 * still on their way to it, keeps what was chosen for them.
 */
function useOpenPage(): void {
  const navigate = useNavigate();
  useEffect(() => {
    let gone = (): void => undefined;
    const left = new Promise<void>((resolve) => {
      gone = resolve;
    });
    const close = useStart.getState().openPage((key) => {
      navigate(`/sessions/${key}`, { replace: true });
      return left;
    });
    return () => {
      close();
      gone();
      // The box hands its dictation on in a cleanup of its own, which comes after this one.
      queueMicrotask(forgetUnneeded);
    };
  }, [navigate]);
}

/** Forgets what was chosen on a page that is closed and has nothing left to start with. */
function forgetUnneeded(): void {
  const { leave, run, forgetChoices } = useStart.getState();
  const written = useDrafts.getState().drafts[NEW_SESSION] !== undefined;
  const awaited = useDictationJobs.getState().jobs[NEW_SESSION]?.phase === 'finishing';
  if (leave === null && run === null && !written && !awaited) forgetChoices();
}
