/**
 * The rows of a long list that stay wherever it is scrolled (`useRowsInSight.ts`): the one the focus is
 * in, or was in last, and one with a menu or a dialog of its own. The keyboard goes through all of them,
 * those that were not drawn when it set out included.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RequestError } from '../src/lib/ws';
import { useSessions } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { HEAD, layOut, OVER, ROW, scrollTo, scrollToEnd } from './listLayout';
import {
  activeOn,
  archive,
  archivedOn,
  change,
  drawn,
  hold,
  mac,
  minutesOld,
  nameOf,
  names,
  PLACES,
  rowOf,
  showPage,
  showSidebar,
} from './longList';
import { stubResizeObserver } from './resizes';

const realClose = useSessions.getState().close;

beforeEach(() => {
  stubResizeObserver();
  layOut();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  useSessions.setState({ close: realClose });
  document.documentElement.scrollTop = 0;
});

/** Scrolls until this row of the only list, which has so many heads over it, is the first in sight. */
const scrollToRow = (place: number, heads: number): void => scrollTo(OVER + heads * HEAD + place * ROW);

const openerOf = (name: string): HTMLElement =>
  rowOf(name).querySelector<HTMLElement>('.session-item-open')!;
const moreOf = (name: string): HTMLElement =>
  within(rowOf(name)).getByRole('button', { name: strings.a11y.openMenu });
const crossOf = (name: string): HTMLElement =>
  within(rowOf(name)).getByRole('button', { name: strings.sessions.close });

const focus = (el: HTMLElement): void => act(() => el.focus());

/** Which row has the focus, and on which of its buttons. */
const focused = (): string => {
  const button = document.activeElement!;
  const row = button.closest('.session-item');
  const name = row?.querySelector('.session-item-title')?.textContent;
  return `${name}, ${button.matches('.session-item-open') ? 'open' : 'more'}`;
};

describe('the keyboard in a long list', () => {
  const COUNT = 70;
  const everyStop = names(0, COUNT).flatMap((name) => [`${name}, open`, `${name}, more`]);

  it('comes to every row and its buttons with Tab, and with Shift+Tab', async () => {
    hold(archivedOn(mac, COUNT));
    showSidebar();
    expect(drawn(archive())).toHaveLength(31);
    const user = userEvent.setup({ delay: null });
    const walk = async (shift: boolean): Promise<string[]> => {
      const stops: string[] = [];
      for (let stop = 0; stop < everyStop.length; stop += 1) {
        await user.tab({ shift });
        stops.push(focused());
      }
      return stops;
    };

    focus(document.querySelector<HTMLElement>('.archive-head')!);
    expect(await walk(false)).toEqual(everyStop);

    await user.tab();
    expect(document.querySelector('.sidebar-foot')).toContainElement(document.activeElement as HTMLElement);
    expect(await walk(true)).toEqual([...everyStop].reverse());
  }, 20_000);
});

describe.each(PLACES)('a row of an Archive of 450 %s', (_, showList) => {
  beforeEach(() => {
    hold(archivedOn(mac, 450));
    showList();
    scrollToRow(220, 2);
  });

  /** An update gives a row another place, far from what is in sight and neither the first nor the last. */
  const goesFarAway = (name: string): void => change(name, { updated_at: minutesOld(49.5) });

  it('stays with the focus in it, and those beside it, wherever the list is scrolled', () => {
    const opener = openerOf(nameOf(225));
    focus(opener);

    scrollToEnd();
    expect(opener).toHaveFocus();
    expect(drawn(archive())).toEqual([nameOf(0), ...names(224, 227), ...names(420, 450)]);

    focus(openerOf(nameOf(440)));
    expect(drawn(archive())).toEqual([nameOf(0), ...names(420, 450)]);
  });

  it('stays with the focus in it when it takes a place far away', () => {
    const opener = openerOf(nameOf(225));
    focus(opener);

    goesFarAway(nameOf(225));

    expect(opener).toHaveFocus();
    expect(drawn(archive()).slice(1, 4)).toEqual([nameOf(49), nameOf(225), nameOf(50)]);
  });

  it('stays with its menu open', () => {
    // A right-click leaves the focus where it was.
    fireEvent.contextMenu(rowOf(nameOf(225)), { clientX: 60, clientY: 200 });
    goesFarAway(nameOf(225));
    expect(screen.getByRole('menu', { name: nameOf(225) })).toBeInTheDocument();
  });

  it('has the focus back from the dialog that Rename opened', async () => {
    const more = moreOf(nameOf(225));
    await userEvent.click(more);
    await userEvent.click(screen.getByRole('menuitem', { name: strings.bar.rename }));
    goesFarAway(nameOf(225));

    const dialog = within(screen.getByRole('dialog'));
    await userEvent.click(dialog.getByRole('button', { name: strings.common.cancel }));

    expect(more).toHaveFocus();
  });
});

describe('a row of a hundred active sessions', () => {
  // Safari gives a button that is clicked no focus, and neither does this.
  const pressClose = (name: string) => fireEvent.click(crossOf(name));

  it('stays with the question of its Close', () => {
    hold(activeOn(mac, 100, { state: 'running' }));
    showPage();
    scrollToRow(50, 1);
    pressClose(nameOf(55));

    change(nameOf(55), { updated_at: minutesOld(4.5) });

    expect(screen.getByRole('dialog')).toHaveTextContent(strings.sessions.closeBody);
  });

  it('stays while its Close is on its way, whose refusal is said there, and goes after that', async () => {
    let refuse = (_: RequestError): void => undefined;
    useSessions.setState({
      close: () => new Promise((_, reject) => (refuse = reject)),
    });
    hold(activeOn(mac, 100));
    showPage();
    scrollToRow(50, 1);
    pressClose(nameOf(55));
    scrollTo(0);

    await act(async () => refuse(new RequestError({ code: 'conflict', message: 'the device said no' })));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent(strings.sessions.busy);

    fireEvent.click(within(dialog).getByRole('button', { name: strings.common.cancel }));
    scrollTo(1);
    expect(rowOf(nameOf(55))).toBeUndefined();
  });

  it('keeps the focus when the list becomes too long to have all of its rows', () => {
    const sessions = activeOn(mac, 61);
    hold(sessions.slice(1));
    showPage();
    const opener = openerOf(nameOf(55));
    focus(opener);

    act(() => useSessions.getState().upsert(sessions[0]!));

    expect(rowOf(nameOf(55))).toHaveAttribute('aria-setsize', '61');
    expect(rowOf(nameOf(45))).toBeUndefined();
    expect(opener).toHaveFocus();
  });
});
