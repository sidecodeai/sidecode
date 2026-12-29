/**
 * A message that came back waits in its draft with the reason, wherever the person is meanwhile. That
 * its computer is offline is over the moment that computer is back, and nobody has to look at the
 * draft for that. What a page says itself is in chat-page-connection.test.tsx.
 */
import { beforeEach, expect, it } from 'vitest';
import { devices as fixtures } from '../mock/fixtures';
import type { Device } from '../src/protocol/types';
import '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { sessionKey } from '../src/stores/sessions';
import { NEW_SESSION, useStart } from '../src/stores/start';
import { strings } from '../src/strings';

const is = (device_id: string, online: boolean): Device => ({ ...fixtures[0]!, device_id, online });
const list = () => useDevices.getState();
const draft = (key: string) => draftOf(key)(useDrafts.getState());
const comeBack = (key: string, reason: string) =>
  useDrafts.getState().refuse(key, { text: 'run the tests', attachments: [], reason });

const HERE = sessionKey('dev-mac', 'ses-1');
const ELSEWHERE = sessionKey('dev-ci', 'ses-2');
const { deviceOffline } = strings.errors;

beforeEach(() => {
  useDrafts.getState().reset();
  useStart.getState().reset();
  list().replaceAll([is('dev-mac', false), is('dev-ci', false)]);
});

it.each([
  ['the gateway says so', () => list().upsert(is('dev-mac', true))],
  ['a new connection brings the list', () => list().replaceAll([is('dev-mac', true), is('dev-ci', false)])],
])('goes from every draft for the computer once %s, and leaves the words', (_, back) => {
  const second = sessionKey('dev-mac', 'ses-3');
  for (const key of [HERE, second, ELSEWHERE]) comeBack(key, deviceOffline);

  back();
  for (const key of [HERE, second]) {
    expect(draft(key)).toMatchObject({ text: 'run the tests', refused: [] });
  }
  expect(draft(ELSEWHERE).refused).toEqual([deviceOffline]);
});

it('goes from the new-session page with the computer chosen there, and with no other', () => {
  useStart.getState().pickDevice('dev-mac');
  comeBack(NEW_SESSION, deviceOffline);
  list().upsert(is('dev-ci', true));
  expect(draft(NEW_SESSION).refused).toEqual([deviceOffline]);

  list().upsert(is('dev-mac', true));
  expect(draft(NEW_SESSION)).toMatchObject({ text: 'run the tests', refused: [] });
});

it('stays while the computer was never said to be offline', () => {
  list().upsert(is('dev-mac', true));
  comeBack(HERE, deviceOffline);
  list().upsert({ ...is('dev-mac', true), name: 'studio' });
  // A sign-out empties the list, and what the next one brings is not back but there.
  list().replaceAll([]);
  list().replaceAll([is('dev-mac', true)]);
  expect(draft(HERE).refused).toEqual([deviceOffline]);
});

it('stays if it is about something else', () => {
  comeBack(HERE, strings.errors.timeout);
  list().upsert(is('dev-mac', true));
  expect(draft(HERE).refused).toEqual([strings.errors.timeout]);
});
