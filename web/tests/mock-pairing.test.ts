/** What the mock hands out for a pairing has the shape of what the gateway does, the command to the letter. */
import { expect, it } from 'vitest';
import { claimToken, installCommand, pairingCode } from '../mock/pairing';
import { fixturesAvailable, readFixture } from './fixtures';

interface PairingResponse {
  code: string;
  install: { macos: string; linux: string };
}

it.runIf(fixturesAvailable())('writes the command the gateway writes, on one line for either system', () => {
  const { code, install } = readFixture<PairingResponse>('http/devices.pairing.response.json');
  const command = installCommand('https://rc.example.com', code);
  expect([install.macos, install.linux]).toEqual([command, command]);
  expect(command).not.toContain('\n');
});

it('mints codes and tokens a person can read back', () => {
  expect(pairingCode()).toMatch(/^RC-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/);
  expect(claimToken()).toMatch(/^[0-9A-HJKMNP-TV-Z]{26}$/);
});
