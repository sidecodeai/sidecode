import { LaptopMinimal } from 'lucide-react';
import { MarkDisc, type MarkDiscProps } from '../../components/MarkDisc';
import { cx } from '../../lib/cx';

/**
 * A computer's mark, the same outline laptop whatever its platform: the app
 * cannot tell a laptop from a desktop. Its ring is that of its update, turning
 * while one runs and red once it has failed, which the words beside it say too.
 */
export function DeviceDisc({ className, ...disc }: Omit<MarkDiscProps, 'label'>) {
  return (
    <MarkDisc {...disc} className={cx('device-disc', className)}>
      <LaptopMinimal className="device-glyph" strokeWidth={1.5} aria-hidden />
    </MarkDisc>
  );
}
