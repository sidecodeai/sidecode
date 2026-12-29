import '@testing-library/jest-dom/vitest';
import { beforeEach, vi } from 'vitest';
import type * as MarkdownRenderer from '../src/features/chat/markdownRenderer';
import { forgetClosing } from '../src/features/chat/cards/pressApart';
import type * as ConnectedAppsApi from '../src/features/connected-apps/connectedAppsApi';
import { useDrafts } from '../src/stores/drafts';

// A draft lives for the tab's life (`docs/DESIGN.md` § "The composer"), and so does
// when a card of a conversation closed last; what holds them is module state. Each
// test is its own tab.
beforeEach(() => {
  forgetClosing();
  useDrafts.getState().reset();
});

// jsdom lays nothing out, so a page in it would have no width to place a panel in
// (`popoverPlacement.ts`). It has all of its window's: no scroll bar stands beside it.
Object.defineProperty(document.documentElement, 'clientWidth', {
  configurable: true,
  get: () => window.innerWidth,
});

// Nor does it scroll, and it lacks the call that brings an element into the window.
Element.prototype.scrollIntoView = () => undefined;

// It lacks the one that says where a stretch of a text stands, too (`cutWords.ts`):
// nowhere, unless a test says otherwise (`lineEnds.ts`).
Range.prototype.getClientRects = () => [] as unknown as DOMRectList;

// A71: every test opens Settings on a gateway without the MCP connector, which
// answers its list with 404, except the connector's own (`connected-apps.test.tsx`),
// which unmocks this and answers from a stubbed gateway. Nothing here may import
// the store that reads it, or that store would keep this stand-in.
vi.mock('../src/features/connected-apps/connectedAppsApi', async (importOriginal) => ({
  ...(await importOriginal<typeof ConnectedAppsApi>()),
  fetchConnectedApps: async () => ({ status: 'absent' }),
}));

// What draws the replies is fetched as soon as somebody is signed in. It is large,
// and while it loads the page stands still for longer than a test waits for what is
// on it, so no test fetches it ahead except the two about that fetch
// (`markdownAhead.test.tsx`, `staleBuild.test.tsx`), which unmock this. A reply that
// a test draws still asks for it.
vi.mock('../src/features/chat/markdownRenderer', async (importOriginal) => ({
  ...(await importOriginal<typeof MarkdownRenderer>()),
  fetchMarkdownAhead: async () => undefined,
}));
