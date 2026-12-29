/** A patch of three files as the device sends one of Codex, for the tests of what is drawn of it. */
import type { DiffInfo } from '../src/protocol/types';

export const threeFilesTitle = '/Users/me/dev/web/package.json +2 more';

export const threeFiles = {
  path: '/Users/me/dev/web/package.json',
  additions: 3,
  deletions: 3,
  patch: `--- a/package.json
+++ b/package.json
@@ -4,4 +4,4 @@
   "devDependencies": {
-    "vite": "^5.4.0"
+    "vite": "^6.0.0"
   }
--- /dev/null
+++ b/src/lib/clock.ts
@@ -0,0 +1,2 @@
+export const now = () => performance.now();
+export const later = (ms: number) => now() + ms;
--- a/db/seed.sql
+++ /dev/null
@@ -1,2 +0,0 @@
--- what every test begins with
-insert into users values (1);
`,
} satisfies DiffInfo;
