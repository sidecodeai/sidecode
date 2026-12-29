import { afterEach, describe, expect, it } from 'vitest';
import { optionLabel } from '../src/lib/optionLabel';
import { stringTables } from '../src/strings';
import { useSettings } from '../src/stores/settings';

afterEach(() => useSettings.setState({ language: 'en' }));

/**
 * Every label a device writes itself, by the file of `client/rc_client/agents`
 * it was copied from. A label added there is added here and to the tables.
 */
const DEVICE_LABELS: Record<string, string[]> = {
  'claude/adapter.py': ['Allow', 'Allow for this session', 'Deny'],
  'claude/plugin.py': [
    'Default',
    'Ask before edits',
    'Auto-accept edits',
    'Plan mode',
    'Bypass permissions',
    'Low',
    'Medium',
    'High',
    'Extra high',
    'Max',
  ],
  'codex/adapter.py': [
    'Approve',
    'Approve for this session',
    'Decline',
    'Stop the turn',
    'Grant for this turn',
    'Grant for this session',
  ],
  'codex/daemon/approvals.py': [
    'Allow',
    'Allow for this session',
    'Always allow commands like this',
    'Deny',
  ],
  // `Fast` is the name Codex's own catalogue has for its one faster tier.
  'codex/models.py': ['Minimal', 'Low', 'Medium', 'High', 'Extra high', 'Max', 'Ultra', 'Fast'],
  'codex/plugin.py': ['Ask for everything', 'Ask when needed', 'Never ask'],
  'grok/catalog.py': ['Minimal', 'Low', 'Medium', 'High', 'Extra high'],
  'grok/dialogs.py': ['Allow', 'Deny'],
  'grok/plugin.py': [
    'Ask when needed',
    'Auto-accept edits',
    'Auto mode',
    'Deny unless allowed',
    'Plan mode',
    'Bypass permissions',
  ],
  'pi/approvals.py': ['Allow', 'Allow for this session', 'Deny'],
  'pi/catalog.py': [
    'Off',
    'Minimal',
    'Low',
    'Medium',
    'High',
    'Extra high',
    'Max',
    'Ask for everything',
    'Ask when needed',
    'Never ask',
  ],
  'antigravity/options.py': [
    'Low',
    'Medium',
    'High',
    'Extra',
    'Bypass permissions',
    'Default',
    'Accept edits',
    'Auto',
    'Plan',
  ],
};

/** Those of `claude/plans.py`, which the plan card names by their ids instead. */
const PLAN_LABELS: Record<string, string> = {
  plan_accept_edits: 'Yes, auto-accept edits',
  plan_manual: 'Yes, manually approve edits',
  plan_keep: 'No, keep planning',
  plan_shorten: 'Ask for a shorter plan',
};

const HAN = /\p{Script=Han}/u;

describe('a label the device writes itself', () => {
  it('is drawn as it was sent, in English', () => {
    for (const label of Object.keys(stringTables.en.labels.option)) {
      expect(optionLabel(label)).toBe(label);
    }
  });

  it.each(Object.entries(DEVICE_LABELS))('has a word in Chinese, every one of %s', (_, labels) => {
    useSettings.setState({ language: 'zh-Hans' });
    for (const label of labels) expect(optionLabel(label), label).toMatch(HAN);
  });

  it('is named by its id where it is one of the plan card’s', () => {
    expect(stringTables.en.chat.planOptions).toEqual(PLAN_LABELS);
    const chinese = stringTables['zh-Hans'].chat.planOptions;
    for (const id of Object.keys(PLAN_LABELS)) expect(chinese[id], id).toMatch(HAN);
  });

  it.each([
    // Yes and No are how Grok names its own two buttons, which its device passes on.
    ['允许一次', ['Allow', 'Approve', 'Allow once', 'Yes']],
    ['本会话都允许', ['Allow for this session', 'Approve for this session', 'Grant for this session']],
    ['同类命令都允许', ['Always allow commands like this']],
    ['始终允许', ['Always allow', 'Allow always']],
    ['这一轮都允许', ['Grant for this turn']],
    ['拒绝', ['Deny', 'Decline', 'Reject', 'Reject once', 'No']],
    ['始终拒绝', ['Always reject', 'Reject always']],
    ['停下这一轮', ['Stop the turn']],
    ['编辑前询问', ['Ask before edits']],
    ['自动接受编辑', ['Auto-accept edits', 'Accept edits']],
    ['计划模式', ['Plan mode', 'Plan']],
    ['跳过权限确认', ['Bypass permissions']],
    ['每次都询问', ['Ask for everything']],
    ['需要时询问', ['Ask when needed']],
    ['从不询问', ['Never ask']],
    ['自动模式', ['Auto mode', 'Auto']],
    ['未允许的都拒绝', ['Deny unless allowed']],
    ['默认', ['Default']],
    ['关', ['Off']],
    ['最低', ['Minimal']],
    ['低', ['Low']],
    ['中', ['Medium']],
    ['高', ['High']],
    ['很高', ['Extra high', 'Extra']],
    ['最高', ['Max']],
    ['极限', ['Ultra']],
    ['快速', ['Fast']],
  ])('is %s in Chinese', (chinese, labels) => {
    useSettings.setState({ language: 'zh-Hans' });
    for (const label of labels) expect(optionLabel(label)).toBe(chinese);
  });
});

describe('any other label', () => {
  it('is drawn as it was sent, whatever the language: a model’s name, an agent’s own words', () => {
    useSettings.setState({ language: 'zh-Hans' });
    const others = ['Opus', 'Sonnet', 'Haiku', 'Fable', 'GPT-5', 'Grok 4.6', 'Gemini 4 Neon'];
    others.push('Yes, and always allow npm', 'allow once', 'max', '允许', '', 'constructor');
    for (const label of others) expect(optionLabel(label)).toBe(label);
  });
});
