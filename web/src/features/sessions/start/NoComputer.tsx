import { useState } from 'react';
import { Plus } from 'lucide-react';
import { strings } from '../../../strings';
import { AddDeviceModal } from '../../devices/AddDeviceModal';

/** Nothing can start a session now. One that comes online takes this one's place by itself. */
export function NoComputer() {
  const [adding, setAdding] = useState(false);
  return (
    <>
      <p className="start-lead">{strings.start.noDevice}</p>
      <button type="button" className="start-add glass" onClick={() => setAdding(true)}>
        <Plus aria-hidden />
        {strings.devices.add}
      </button>
      <AddDeviceModal open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
