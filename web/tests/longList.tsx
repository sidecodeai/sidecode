/**
 * The session list with hundreds of rows, beside a conversation and on the Sessions page: the sessions,
 * the two places, and how a test finds its way in them. `listLayout.ts` lays them out.
 */
import { Profiler, type ReactNode } from 'react';
import { act, render, type RenderResult } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { vi } from 'vitest';
import { Sidebar } from '../src/features/chat/Sidebar';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import type { Device, Session } from '../src/protocol/types';
import { useDevices } from '../src/stores/devices';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { devices, session } from '../mock/fixtures';

export const [mac, ci] = devices as [Device, Device];

/** Session 0 is the newest, and each after it a minute older. */
const NEWEST = 1_800_000_000;
export const minutesOld = (minutes: number): number => NEWEST - minutes * 60;

/** So many sessions of a computer that it drives itself, named by their places in the list. */
export const activeOn = (device: Device, count: number, over: Partial<Session> = {}): Session[] =>
  Array.from({ length: count }, (_, i) =>
    session({
      session_id: `${device.device_id}-${i}`,
      device_id: device.device_id,
      title: nameOf(i, device),
      cwd: '/Users/me/dev/gateway',
      updated_at: minutesOld(i),
      ...over,
    }),
  );

export const archivedOn = (device: Device, count: number): Session[] =>
  activeOn(device, count, { control: 'none' });

export const nameOf = (place: number, device = mac): string => `${place} of ${device.name}`;

/** The names from one place up to another, without that one. */
export const names = (from: number, to: number, device = mac): string[] =>
  Array.from({ length: to - from }, (_, i) => nameOf(from + i, device));

/** An account with these sessions, every Archive of it open. */
export function hold(sessions: Session[]): void {
  useDevices.setState({ devices, loaded: true, error: null });
  useSettings.setState({
    collapsedDevices: [],
    archiveExpanded: devices.map((device) => device.device_id),
    language: 'en',
  });
  useSessions.setState({
    sessions: Object.fromEntries(sessions.map((s) => [keyOf(s), s])),
    loaded: true,
    agentFilter: null,
    statusFilter: 'all',
  });
}

const sessionOf = (name: string): Session =>
  Object.values(useSessions.getState().sessions).find((s) => s.title === name)!;

/** The session of this name changes, as an update from the gateway says. */
export const change = (name: string, over: Partial<Session>): void =>
  act(() => useSessions.getState().upsert({ ...sessionOf(name), ...over }));

/** All of them may change at once, as in a list that is loaded anew. */
export const changeAll = (over: (session: Session) => Partial<Session>): void =>
  act(() => {
    const sessions = Object.entries(useSessions.getState().sessions);
    useSessions.setState({
      sessions: Object.fromEntries(sessions.map(([key, s]) => [key, { ...s, ...over(s) }])),
    });
  });

/** It is no more. */
export function remove(name: string): void {
  const { device_id, session_id } = sessionOf(name);
  act(() => useSessions.getState().remove(device_id, session_id));
}

/** One call for each time that React draws anything of the page. */
export const draws = vi.fn();

const show = (page: ReactNode): RenderResult =>
  render(
    <MemoryRouter>
      <Profiler id="page" onRender={draws}>
        {page}
      </Profiler>
    </MemoryRouter>,
  );

export const showSidebar = (): RenderResult =>
  show(<Sidebar activeKey={null} deviceId={null} onNewSession={vi.fn()} />);

export const showPage = (): RenderResult => show(<SessionsPage />);

export const PLACES: [string, () => RenderResult][] = [
  ['beside a conversation', showSidebar],
  ['on the Sessions page', showPage],
];

const listUnder = (head: string, device: Device): HTMLElement =>
  [...document.querySelectorAll('.session-group')]
    .find((group) => group.querySelector('.device-head-name')?.textContent === device.name)!
    .querySelector(`${head} + ul`)!;

export const activeList = (device = mac): HTMLElement => listUnder('.device-head', device);
export const archive = (device = mac): HTMLElement => listUnder('.archive-head', device);

export const titleOf = (row: Element): string =>
  row.querySelector('.session-item-title')!.textContent;
export const titles = (rows: Iterable<Element>): string[] => [...rows].map(titleOf);

/** The names of the rows a list has in the page, from the top. */
export const drawn = (list: Element): string[] => titles(list.querySelectorAll('.session-item'));

export const rowOf = (name: string): HTMLElement =>
  [...document.querySelectorAll<HTMLElement>('.session-item')].find((row) => titleOf(row) === name)!;
