import { ask, casesFile } from './cases';
import type { InterfaceLanguage } from '../../src/protocol/types';
import { stringTables } from '../../src/strings';
import type { InBoth } from './bothLanguages';
import { type Argument, type Group, keysIn, type Leaf } from './stringKeys';

/** One, two and many, and only the numbers a key is ever used with. */
const COUNTS = [[1], [2], [12]];
const SEVERAL = [[2], [12]];
const WHO = [['Claude Code']];

/** What the keys that take something are asked with. */
const ARGUMENTS: Readonly<Record<string, readonly (readonly Argument[])[]>> = {
  'list.workingFor': [['4m']],
  'list.resumesAt': [['3:50 PM']],
  'list.resumesAbout': [['3:50 PM']],
  'list.quotaBack': [['3:50 PM']],
  'quota.left': [[0], [36], [100]],
  'quota.resets': [['3d']],
  'quota.readAt': [['3m ago']],
  'steps.again': SEVERAL,
  'steps.now.shell': [['pytest']],
  'steps.now.read': [['session.py']],
  'steps.now.edit': [['tokens.py']],
  'steps.now.write': [['CHANGELOG.md']],
  'steps.now.search': [['verify_token']],
  'steps.now.web': [['docs.astral.sh']],
  'steps.now.tool': [['get_issue']],
  'steps.now.subagent': [['Audit the clocks']],
  'steps.now.todo': [[]],
  'steps.andMore': [
    ['a.py', 1],
    ['a.py', 2],
    ['a.py', 12],
  ],
  // Only Chinese words need it, and not those that say it themselves.
  'steps.beforeDescription': [
    ['Run the auth tests'],
    ['跑完整的认证测试'],
    ['在后台启动服务'],
    ['正在重建索引'],
    ['npm 装依赖'],
  ],
  'steps.thoughtFor': [['12s']],
  'steps.parts': SEVERAL,
  'steps.someFailed': COUNTS,
  'steps.nested': COUNTS,
  'steps.earlier': SEVERAL,
  'steps.moreFiles': SEVERAL,
  'steps.starting': WHO,
  'steps.offline': [['Mac Studio']],
  'subagents.working': COUNTS,
  'subagents.atWork': COUNTS,
  'subagents.count': COUNTS,
  'compose.ask': WHO,
  'compose.startAgain': [['Claude Code', '{how}']],
  'compose.setUpAndStart': [['rc-client shim install', 'Mac Studio', 'Claude Code', '{how}']],
  'compose.adminFirst': [['{hint}']],
  'compose.attachTooMany': [[100]],
  'compose.attachTooLarge': [['film.mp4', '6.0 MiB']],
  'compose.attachFailed': [['film.mp4']],
  'compose.noRoom': [['film.mp4']],
  'compose.uploading': [[37, '1.2 GiB', '3.1 GiB']],
  'compose.uploadWaiting': [[37]],
  'compose.suggested': [['Yes, commit it']],
  'compose.onlyInTerminal': [['theme']],
  'approvals.wants.shell': WHO,
  'approvals.wants.edit': WHO,
  'approvals.wants.write': WHO,
  'approvals.wants.read': WHO,
  'approvals.wants.search': WHO,
  'approvals.wants.web': WHO,
  'approvals.wants.tool': WHO,
  'approvals.wants.subagent': WHO,
  'approvals.wants.todo': WHO,
  'approvals.wants.access': WHO,
  'approvals.runThis': WHO,
  // A path stands apart from the Chinese before it, and more Chinese does not.
  'approvals.access.read': [['~/dev/shared'], ['项目文件夹']],
  'approvals.access.write': [['~/dev/shared'], ['项目文件夹']],
  'approvals.access.deny': [['~/dev/shared'], ['项目文件夹']],
  'approvals.access.inProject': [['docs/notes.md']],
  'approvals.asks': WHO,
  'approvals.plan': WHO,
  'approvals.questions': SEVERAL,
  'approvals.files': SEVERAL,
  'start.branch': [['main']],
};

const groupsOf = (language: InterfaceLanguage): Group => {
  const { labels, ...said } = stringTables[language];
  const { list, quota, steps, bar, subagents, files, compose, approvals, start } = said;
  const option = { option: labels.option };
  return { list, quota, steps, bar, subagents, files, compose, approvals, start, labels: option } as unknown as Group;
};

const KEYS = new Map(keysIn(groupsOf('en'), groupsOf('zh-Hans')));

const QUESTIONS = [...KEYS].flatMap(([name, { en }]): { name: string; args?: readonly Argument[] }[] => {
  if (typeof en === 'string') return [{ name }];
  const sets = ARGUMENTS[name];
  if (sets === undefined) throw new Error(`${name} takes something: say here what to ask it with`);
  return sets.map((args) => (args.length === 0 ? { name } : { name, args }));
});

const said = (leaf: Leaf, args: readonly Argument[]): string => (typeof leaf === 'string' ? leaf : leaf(...args));

casesFile('words', 'What the interface says, key by key, in both of its languages.', {
  cases: ask(QUESTIONS, ({ name, args = [] }) => {
    const { en, 'zh-Hans': chinese } = KEYS.get(name) as InBoth<Leaf>;
    return { words: { en: said(en, args), 'zh-Hans': said(chinese, args) } };
  }),
});
