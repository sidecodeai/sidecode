/** Rows about files: which are named, which are counted, and by which verb. */
import { tool, type Event } from '../events';
import { conversation } from './conversation';

const counted = (id: string, title: string, more: Event = {}): Event => tool(id, 'read', title, more);
const changed = (id: string, kind: 'edit' | 'write', path: string, additions: number, deletions: number, title = path): Event =>
  tool(id, kind, title, { diff: { path, additions, deletions } });

export const files = [
  conversation('one file that was read three times', ['r1', 'r2', 'r3'].map((id) => tool(id, 'read', 'a.py'))),
  conversation('two files of one name, told apart by their folders', [
    tool('r1', 'read', 'web/src/index.ts'),
    tool('r2', 'read', 'gateway/index.ts'),
  ]),
  conversation('a patch to three files, of which the device names one', [changed('p1', 'edit', 'a.py', 9, 4, 'a.py +2 more')]),
  conversation('two files, of which the device names one', [counted('r1', 'src/a.py +1 more')]),
  conversation('files the device counted add up over the steps of a row', [
    counted('r1', 'src/a.py +2 more'),
    counted('r2', 'b.py +1 more'),
    counted('r3', 'c.py'),
  ]),
  conversation('files the device counted behind one it named alone', [counted('r1', 'c.py'), counted('r2', 'src/a.py +2 more')]),
  conversation('the same counted files read again', [counted('r1', 'src/a.py +2 more'), counted('r2', 'src/a.py +2 more')]),
  conversation('a file whose name ends like a count, by what the tool was given', [
    counted('r1', 'notes +2 more', { input: { file_path: '/dev/orbit/notes +2 more' } }),
  ]),
  conversation('a count behind a name that ends like one', [changed('e1', 'edit', 'notes +2 more', 1, 0, 'notes +2 more +1 more')]),
  conversation('two changes, with their lines added up', [
    changed('e1', 'edit', 'conftest.py', 8, 1),
    changed('e2', 'edit', 'session.py', 12, 4),
  ]),
  conversation('more files written than edited', [tool('w1', 'write', 'a.py'), tool('w2', 'write', 'b.py'), tool('e1', 'edit', 'c.py')]),
  conversation('as many files written as edited', [tool('w1', 'write', 'a.py'), tool('e1', 'edit', 'c.py')]),
  conversation('a file on Windows', [tool('r1', 'read', 'C:\\dev\\orbit\\src\\main.ts')]),
];
