/** Leaves the app for another origin: the address an app asked to be sent back to (A71). */
export function redirectTo(url: string): void {
  window.location.assign(url);
}
