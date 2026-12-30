/**
 * A83's words, exactly as `protocol/PROTOCOL.md` 8.1 freezes them (U1–U13): the page before suggested
 * replies are turned on, their row in Settings, and what a screen reader hears at the field, in English
 * and in 中文. `%@` stands for the provider's name, or for the suggestion; a line without it is said
 * where the gateway names no provider.
 */
import { describe, expect, it } from 'vitest';
import { stringTables } from '../src/strings';

type Entry = string | ((said: string | null) => string);

/** Each id, where the tables keep it, and its English and Chinese words. */
const FROZEN: [string, string, string, string][] = [
  ['U1', 'settings.suggestionsConsent.title', 'Turn on suggested replies?', '开启智能提示？'],
  ['U2', 'settings.suggestionsConsent.lead', 'When your agent has finished and waits for you, a reply you may want to give appears in grey in the empty message field.', '当 Agent 完成一轮、等你回复时，空输入框里会用灰字提示你可能想说的话。'],
  ['U3', 'settings.suggestionsConsent.sends', 'When you have a conversation open and its agent has finished, its last few messages (yours, the agent\'s replies, the names of the tools it ran and its errors) go through this gateway to %@, a third-party AI model provider. Tool output is not sent.', '当你打开着一个对话、并且 Agent 已完成一轮时，该对话的最近几条消息（你的消息、Agent 的回复、它运行的工具名称和报错）会经由此网关发送给第三方 AI 模型服务商 %@。工具输出不会发送。'],
  ['U4', 'settings.suggestionsConsent.sends', 'When you have a conversation open and its agent has finished, its last few messages (yours, the agent\'s replies, the names of the tools it ran and its errors) go through this gateway to a third-party AI model chosen by this gateway\'s operator. Tool output is not sent.', '当你打开着一个对话、并且 Agent 已完成一轮时，该对话的最近几条消息（你的消息、Agent 的回复、它运行的工具名称和报错）会经由此网关发送给该网关运营者选用的第三方 AI 模型。工具输出不会发送。'],
  ['U5', 'settings.suggestionsConsent.yours', 'A suggestion is never sent by itself. You put it into the field, change it if you like, and send it.', '提示不会自动发送。由你把它填入输入框，可以修改，再由你发送。'],
  ['U6', 'settings.suggestionsConsent.caution', 'Replies can include anything an agent printed, such as secrets. Suggestions are made by AI and can be wrong.', '回复可能包含 Agent 打印的任何内容，例如密钥。提示由 AI 生成，可能有误。'],
  ['U8', 'settings.suggestionsConsent.account', 'This permission is your account\'s, on every device. Signing out does not withdraw it; turning suggested replies off in Settings does.', '此许可属于你的账户、对所有设备生效。退出登录不会撤回它；在“设置”中关闭智能提示即可撤回。'],
  ['U9', 'settings.suggestions', 'Suggested replies', '智能提示'],
  ['U10', 'settings.suggestionsNote', 'Suggests in the empty message field what you may want to answer when your agent waits for you. The last few messages of the conversation you have open go through this gateway to %@, a third-party AI model provider. Tool output is not sent. Nothing is sent while it is off.', '当 Agent 等你回复时，在空输入框里提示你可能想说的话。你打开着的对话的最近几条消息会经由此网关发送给第三方 AI 模型服务商 %@。工具输出不会发送。关闭时不会发送任何内容。'],
  ['U11', 'settings.suggestionsNote', 'Suggests in the empty message field what you may want to answer when your agent waits for you. The last few messages of the conversation you have open go through this gateway to a third-party AI model. Tool output is not sent. Nothing is sent while it is off.', '当 Agent 等你回复时，在空输入框里提示你可能想说的话。你打开着的对话的最近几条消息会经由此网关发送给第三方 AI 模型。工具输出不会发送。关闭时不会发送任何内容。'],
  ['U12', 'compose.useSuggestion', 'Use suggestion', '填入提示'],
  ['U13', 'compose.suggested', 'Suggested reply: %@', '智能提示：%@'],
];

function wordsAt(language: 'en' | 'zh-Hans', path: string, said: string | null): string {
  const entry = path.split('.').reduce<unknown>(
    (node, key) => (node as Record<string, unknown>)[key],
    stringTables[language],
  ) as Entry;
  return typeof entry === 'function' ? entry(said) : entry;
}

describe('the words of suggested replies', () => {
  it.each(FROZEN)('%s (%s) reads as frozen, in English and in 中文', (_id, path, en, zh) => {
    const said = en.includes('%@') ? '%@' : null;
    expect(wordsAt('en', path, said)).toBe(en);
    expect(wordsAt('zh-Hans', path, said)).toBe(zh);
  });
});
