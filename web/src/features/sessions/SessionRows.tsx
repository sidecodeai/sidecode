import { Fragment, useMemo } from 'react';
import type { Device, Session } from '../../protocol/types';
import { keyOf, type SessionKey } from '../../stores/sessions';
import { HoldPlace } from './HoldPlace';
import { deviceCanRename } from './rename';
import { SessionItem } from './SessionItem';
import { useRowsInSight } from './useRowsInSight';

interface Props {
  sessions: Session[];
  device: Device;
  now: number;
  activeKey: SessionKey | null;
  full: boolean;
  onOpen: (session: Session) => void;
  onRename: (session: Session) => void;
}

/**
 * The rows of one list, a device's active sessions or its Archive. A list may have hundreds, so a long
 * one draws those near what is in sight and gaps as tall as the others.
 */
export function SessionRows({ sessions, device, activeKey, onRename, ...row }: Props) {
  const keys = useMemo(() => sessions.map(keyOf), [sessions]);
  const { list, long, rows } = useRowsInSight(keys);
  return (
    <>
      {long ? <HoldPlace list={list} /> : null}
      <ul className="session-rows" ref={list}>
        {rows.map(({ place, gap }) => {
          const key = keys[place]!;
          return (
            <Fragment key={key}>
              {gap > 0 ? <li className="session-rows-gap" style={{ height: gap }} aria-hidden /> : null}
              <SessionItem
                {...row}
                sessionKey={key}
                device={device}
                selected={key === activeKey}
                place={long ? place + 1 : undefined}
                count={long ? keys.length : undefined}
                onRename={deviceCanRename(device, sessions[place]!) ? onRename : undefined}
              />
            </Fragment>
          );
        })}
      </ul>
    </>
  );
}
