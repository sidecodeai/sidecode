/**
 * Sends the browser back to the app that asked, at the address the gateway
 * answered with. Only an `https` or `http` address is followed (an app on the
 * person's own computer listens on `http://localhost`); anything else is no
 * address to send a browser to, and the request is treated as not valid.
 */
import { redirectTo } from '../../lib/redirect';

export function leaveTo(url: string): boolean {
  let protocol: string;
  try {
    protocol = new URL(url).protocol;
  } catch {
    return false;
  }
  if (protocol !== 'https:' && protocol !== 'http:') return false;
  redirectTo(url);
  return true;
}
