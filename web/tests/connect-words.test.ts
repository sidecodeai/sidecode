/**
 * A71's words, exactly as `protocol/PROTOCOL.md` 8.1 freezes them (M1–M22 and
 * M24–M34, M23 unused): the connection page's and Settings › Connected apps',
 * access tokens included, in English and in 中文. Copy (M33) and Done (M34)
 * are the app's own `common` words, which read the same. `{client}`, `{host}`, `{account}` and `{date}`
 * stand where the page puts the app's name, its host, the account and a date.
 */
import { describe, expect, it } from 'vitest';
import { stringTables } from '../src/strings';

type Entry = string | ((...args: string[]) => string);

/** Each id, where the tables keep it, and its English and Chinese words. */
const FROZEN: [string, string, string, string][] = [
  ['M1', 'connect.title', 'Connect {client} to SideCode?', '将 {client} 连接到随码？'],
  ['M2', 'connect.asking', '{client} ({host}) is asking to use your SideCode account {account}.', '{client}（{host}）请求使用你的随码账号 {account}。'],
  ['M3', 'connect.unverified', 'SideCode can\'t verify who runs this app. Continue only if you started this connection from an app you trust.', '随码无法核实这个应用由谁运营。只有当你是从信任的应用发起这次连接时，才继续。'],
  ['M4', 'connect.ableTo', 'It will be able to:', '连接后，它可以：'],
  ['M5', 'connect.see', 'See your computers and sessions, and what your coding agents wrote in them', '查看你的电脑和会话，以及 Coding Agent 在其中写下的内容'],
  ['M6', 'connect.start', 'Start sessions and send messages to your coding agents', '新建会话，并给你的 Coding Agent 发消息'],
  ['M7', 'connect.answer', 'Answer your agents\' questions and approval requests, including Always allow', '回答 Agent 的提问和审批请求，包括“总是允许”'],
  ['M8', 'connect.stop', 'Stop a running turn', '停止正在进行的一轮'],
  ['M9', 'connect.where', 'What it sends goes through this gateway to your computer, where the coding agent works with it and sends it to the AI service it is set up to use. What it reads from your sessions goes to {client}.', '它发送的内容经由此网关发到你的电脑，由 Coding Agent 处理，再发送给该 Agent 所设置的 AI 服务。它从会话中读取的内容会发给 {client}。'],
  ['M10', 'connect.nothingSent', 'Nothing is sent to an agent until you allow this. You can disconnect it at any time in Settings › Connected apps.', '你允许之前，不会向 Agent 发送任何内容。你可以随时在“设置 › 已连接应用”中断开它。'],
  ['M11', 'connect.allow', 'Allow', '允许'],
  ['M12', 'connect.cancel', 'Cancel', '取消'],
  ['M13', 'connect.invalid', 'This connection request isn\'t valid. Go back to the app you were connecting and start again.', '这个连接请求无效。请回到你正在连接的应用，重新开始。'],
  ['M14', 'connectedApps.title', 'Connected apps', '已连接应用'],
  ['M15', 'connectedApps.intro', 'Apps you connected to your SideCode account through MCP. They can use your computers and sessions as the connection page said.', '你通过 MCP 连接到随码账号的应用。它们可以按连接时页面所述使用你的电脑和会话。'],
  ['M16', 'connectedApps.empty', 'No apps are connected.', '还没有已连接的应用。'],
  ['M17', 'connectedApps.connected', 'Connected {date}', '连接于 {date}'],
  ['M18', 'connectedApps.lastUsed', 'Last used {date}', '上次使用于 {date}'],
  ['M19', 'connectedApps.notUsed', 'Not used yet', '尚未使用'],
  ['M20', 'connectedApps.unverified', 'Unverified', '未验证'],
  ['M21', 'connectedApps.disconnect', 'Disconnect', '断开'],
  ['M22', 'connectedApps.disconnectConfirm', 'Disconnect {client}? It will no longer be able to use your account.', '断开 {client}？它将无法再使用你的账号。'],
  ['M24', 'connect.otherAccount', 'Use another account', '使用其他账号'],
  ['M25', 'connectedApps.createToken', 'Create access token', '创建访问令牌'],
  ['M26', 'connectedApps.createTokenNote', 'For assistants that ask for an API key instead of a sign-in page. It works only for this gateway\'s MCP server and expires in 90 days.', '适用于要求填写 API 密钥、而不是通过登录页连接的助手。它只能用于此网关的 MCP 服务，90 天后过期。'],
  ['M27', 'connectedApps.tokenName', 'Name', '名称'],
  ['M28', 'connectedApps.create', 'Create', '创建'],
  ['M29', 'connectedApps.copyTokenNow', 'Copy this token now. You won\'t be able to see it again.', '请现在复制此令牌，之后将无法再次查看。'],
  ['M30', 'connectedApps.accessToken', 'Access token', '访问令牌'],
  ['M31', 'connectedApps.expires', 'Expires {date}', '到期于 {date}'],
  ['M32', 'connectedApps.serverUrl', 'Server URL', '服务器地址'],
  ['M33', 'common.copy', 'Copy', '复制'],
  ['M34', 'common.done', 'Done', '完成'],
];

/** The placeholders each id's words carry, in the order the table's function takes them. */
const placeholders = (words: string): string[] => [...new Set(words.match(/\{(client|host|account|date)\}/g) ?? [])];

function wordsAt(language: 'en' | 'zh-Hans', path: string, args: string[]): string {
  const entry = path.split('.').reduce<unknown>(
    (node, key) => (node as Record<string, unknown>)[key],
    stringTables[language],
  ) as Entry;
  return typeof entry === 'function' ? entry(...args) : entry;
}

describe('the connector words', () => {
  it.each(FROZEN)('%s (%s) reads as frozen, in English and in 中文', (_id, path, en, zh) => {
    const args = placeholders(en);
    expect(placeholders(zh)).toEqual(args);
    expect(wordsAt('en', path, args)).toBe(en);
    expect(wordsAt('zh-Hans', path, args)).toBe(zh);
  });
});
