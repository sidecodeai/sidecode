/**
 * What a pairing hands out, made as the gateway makes it
 * (`gateway/rc_gateway/routes/device_routes.py`), so that adding a device to
 * the mock shows what adding one to a real gateway does.
 */

/** Crockford's base 32: no letter that reads as a digit. */
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

const letters = (count: number): string =>
  Array.from({ length: count }, () => ALPHABET[Math.floor(Math.random() * ALPHABET.length)]).join('');

export const pairingCode = (): string => `RC-${letters(4)}-${letters(4)}`;

/** A23: 26 characters, as the gateway mints from 16 random bytes. */
export const claimToken = (): string => letters(26);

/** The command to run on the computer: one whole line, the same for either system. */
export const installCommand = (origin: string, code: string): string =>
  `curl -fsSL ${origin}/install.sh | sh -s -- --pair ${code}`;
