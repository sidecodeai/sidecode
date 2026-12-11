import '@testing-library/jest-dom/vitest';
import { beforeEach, vi } from 'vitest';
import type * as ConnectedAppsApi from '../src/features/connected-apps/connectedAppsApi';
import { useDrafts } from '../src/stores/drafts';

// A draft lives for the tab's life (`docs/DESIGN.md` § "The composer"), and the
// store that holds it is module state. Each test is its own tab.
beforeEach(() => {
  useDrafts.getState().reset();
});

// A71: every test opens Settings on a gateway without the MCP connector, which
// answers its list with 404, except the connector's own (`connected-apps.test.tsx`),
// which unmocks this and answers from a stubbed gateway. Nothing here may import
// the store that reads it, or that store would keep this stand-in.
vi.mock('../src/features/connected-apps/connectedAppsApi', async (importOriginal) => ({
  ...(await importOriginal<typeof ConnectedAppsApi>()),
  fetchConnectedApps: async () => ({ status: 'absent' }),
}));
