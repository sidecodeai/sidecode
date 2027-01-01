import {
  useCallback,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type Ref,
} from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown } from 'lucide-react';
import { cx } from '../lib/cx';
import { strings } from '../strings';
import { pressedInDialogOver } from './dialogPress';
import { useEscapeLayer } from './escapeLayer';
import { useCountedOpen } from './openPopovers';
import { isOutOfWindow, placementFor, visibleWindow, type Align, type Side } from './popoverPlacement';
import { usePagePress } from './usePagePress';
import './popover.css';

/** For what opens a panel without pressing its trigger, a command typed into the composer (A82). */
export interface PopoverHandle {
  /** Opens it from there, where the focus goes back to. */
  openFrom: (opener: HTMLElement | null) => void;
}

interface PopoverProps {
  ref?: Ref<PopoverHandle>;
  label: ReactNode;
  /** What the panel holds. `fromElsewhere`: its trigger was not pressed, so it takes the focus itself. */
  children: (close: () => void, fromElsewhere: boolean) => ReactNode;
  align?: Align;
  side?: Side;
  className?: string;
  triggerClassName?: string;
  /** What the trigger is, for assistive technology. */
  ariaLabel?: string;
  /**
   * The choice the trigger shows, in words. The trigger is then read as what
   * it is and what it is set to, "Device, mac-studio-office, online", as a
   * sighted reader takes both from the field's label and the trigger.
   */
  valueText?: string | null;
  /** What the trigger opens: a menu of actions, or a list to choose from. */
  popup?: 'menu' | 'listbox';
  disabled?: boolean;
  /** What the panel shows is still being read: a press is kept, and opens it once that is there. */
  awaited?: boolean;
  chevron?: boolean;
}

export function Popover({
  ref,
  label,
  children,
  align = 'start',
  side = 'bottom',
  className,
  triggerClassName,
  ariaLabel,
  valueText,
  popup = 'menu',
  disabled,
  awaited = false,
  chevron = true,
}: PopoverProps) {
  const [opened, setOpened] = useState<'by-trigger' | 'from-elsewhere' | null>(null);
  const open = opened !== null;
  const drawn = open && !awaited;
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const panelId = useId();
  useCountedOpen(drawn);
  useImperativeHandle(
    ref,
    () => ({
      openFrom: (from) => {
        opener.current = from;
        setOpened('from-elsewhere');
      },
    }),
    [],
  );
  // What had the focus goes with the panel, so what opened it takes it, and a dialog that an item opens
  // gives it back there. The page stays where it was scrolled to.
  const leave = useCallback((): void => {
    const back = opener.current ?? trigger.current;
    if (panel.current?.contains(document.activeElement)) back?.focus({ preventScroll: true });
    setOpened(null);
  }, []);
  // The panel is a portal on the body, so it is placed against the viewport,
  // before the browser paints and again whenever what it hangs on may have moved:
  // on every scroll, and when that or anything it stands in changes its size. It is
  // open only while the window shows some of the trigger.
  useLayoutEffect(() => {
    if (!drawn) return;
    const place = (): void => {
      const anchor = root.current;
      const el = panel.current;
      if (!anchor || !el) return;
      const at = placementFor(
        anchor.getBoundingClientRect(),
        el.getBoundingClientRect(),
        visibleWindow(),
        align,
        side,
      );
      el.style.left = `${at.left}px`;
      el.style.top = at.top === null ? '' : `${at.top}px`;
      el.style.bottom = at.bottom === null ? '' : `${at.bottom}px`;
    };

    const follow = (): void => {
      if (isOutOfWindow(trigger.current)) leave();
      else place();
    };

    // A key can press the trigger while the page is scrolled away from it. It comes back first.
    if (isOutOfWindow(trigger.current)) trigger.current?.scrollIntoView({ block: 'nearest' });
    place();
    // Capture, so the panel follows a scroll in any pane it is anchored inside.
    window.addEventListener('scroll', follow, true);
    window.addEventListener('resize', follow);
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(follow);
    // The composer's field, as it grows, pushes up a notice over it, which keeps its
    // size, and raises what its own words hang on by the padding of that alone.
    for (let box: Element | null = root.current; box; box = box.parentElement) {
      observer?.observe(box, { box: 'border-box' });
    }
    return () => {
      observer?.disconnect();
      window.removeEventListener('scroll', follow, true);
      window.removeEventListener('resize', follow);
    };
  }, [drawn, align, side, leave]);

  usePagePress(open, (press) => {
    const target = press.target as Node;
    // The panel is a portal, so it is outside the trigger's subtree.
    if (root.current?.contains(target) || panel.current?.contains(target)) return;
    if (pressedInDialogOver(root.current, press)) return;
    setOpened(null);
  });

  // Escape closes the panel alone, not a dialog it is open in, and gives focus
  // back to what opened it.
  useEscapeLayer(open, () => {
    setOpened(null);
    (opener.current ?? trigger.current)?.focus();
  });

  return (
    <div className={cx('popover-root', className)} ref={root}>
      <button
        ref={trigger}
        type="button"
        className={cx('pill', triggerClassName)}
        aria-expanded={drawn}
        aria-haspopup={popup}
        aria-controls={drawn ? panelId : undefined}
        aria-label={ariaLabel && valueText ? strings.a11y.choice(ariaLabel, valueText) : ariaLabel}
        disabled={disabled}
        onClick={() => {
          opener.current = null;
          setOpened(open ? null : 'by-trigger');
        }}
      >
        {label}
        {chevron ? <ChevronDown size={13} aria-hidden className="popover-chevron" /> : null}
      </button>
      {drawn
        ? createPortal(
            <div
              className="popover-panel"
              id={panelId}
              ref={panel}
              // A key that is still held opened the panel, and chooses nothing in it.
              onKeyDown={(e) => {
                if (e.key === 'Enter' && e.repeat) e.preventDefault();
              }}
            >
              <Contents onClose={leave} fromElsewhere={opened === 'from-elsewhere'}>
                {children}
              </Contents>
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

/** What the panel holds, given what closes it. */
function Contents({
  onClose,
  fromElsewhere,
  children,
}: {
  onClose: () => void;
  fromElsewhere: boolean;
  children: PopoverProps['children'];
}) {
  return <>{children(onClose, fromElsewhere)}</>;
}

export interface MenuOption {
  id: string;
  label: ReactNode;
}

interface MenuProps {
  label: ReactNode;
  /**
   * The choice in words, where `label` draws it as more than its words — a
   * dot, a logo. Otherwise the trigger reads the chosen option's own words.
   */
  valueText?: string;
  /** Null while they are still being read; with none to choose from the trigger cannot be pressed. */
  options: MenuOption[] | null;
  value: string | null;
  onSelect: (id: string) => void;
  ariaLabel: string;
  align?: Align;
}

/**
 * A list to choose one from. The trigger shows the choice and is read as the
 * list's name and the choice; the list marks the chosen option as selected.
 */
export function Menu({
  label,
  valueText,
  options,
  value,
  onSelect,
  ariaLabel,
  align,
}: MenuProps) {
  const chosen = options?.find((option) => option.id === value)?.label;
  return (
    <Popover
      label={label}
      ariaLabel={ariaLabel}
      valueText={valueText ?? (typeof chosen === 'string' ? chosen : null)}
      popup="listbox"
      align={align}
      awaited={options === null}
      disabled={options?.length === 0}
    >
      {(close) => (
        <ul className="menu" role="listbox" aria-label={ariaLabel}>
          {options?.map((option) => (
            <li key={option.id} role="none">
              <button
                type="button"
                role="option"
                aria-selected={value === option.id}
                className={cx('menu-item', value === option.id && 'selected')}
                onClick={() => {
                  onSelect(option.id);
                  close();
                }}
              >
                <span className="menu-label">{option.label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
