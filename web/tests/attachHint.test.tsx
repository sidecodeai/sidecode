/**
 * What the composer says over the field of a session its terminal holds: how the next one is
 * written from there and from here (A10, A11, A26, A28). Each way a device joins a terminal has a
 * condition of its own, and the sentence says it. The shim is found by a shell opened after it was
 * installed, Codex with an option and Grok Build in a sandbox join nothing.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render } from '@testing-library/react';
import { Composer } from '../src/features/chat/Composer';
import { attachHint } from '../src/features/chat/attach';
import type { AgentAccount, AgentInfo, Session } from '../src/protocol/types';
import { useDevices } from '../src/stores/devices';
import { useSettings } from '../src/stores/settings';
import {
  claudeAgent,
  claudeNoShim,
  codexAgent,
  codexNoDaemon,
  devices,
  grokAgent,
  grokNoLeader,
  piAgent,
  sessions,
} from '../mock/fixtures';
import { linesEndInside } from './lineEnds';

const piNoExtension: AgentInfo = { ...piAgent, attach_ready: false };

const MAC = 'mac-studio-office';
const hintOf = (agent: AgentInfo | null): string | null => attachHint(agent, MAC);

const speakChinese = () => useSettings.setState({ language: 'zh-Hans' });

afterEach(() => useSettings.setState({ language: 'en' }));

describe('a session started without what joins it, on a device that has it', () => {
  it.each([
    [claudeAgent, 'Start Claude Code again in a new terminal to write both there and here.'],
    [codexAgent, 'Start Codex again without command-line options to write both there and here.'],
    [piAgent, 'Start pi again in the terminal to write both there and here.'],
    [grokAgent, 'Start Grok Build again without a sandbox to write both there and here.'],
  ])('is to be started again ($agent)', (agent, words) => {
    expect(agent.attach_ready).toBe(true);
    expect(hintOf(agent)).toBe(words);
  });

  it.each([
    [claudeAgent, '在新的终端窗口里重新打开 Claude Code，就能在两边一起写。'],
    [codexAgent, '不带命令行选项重新打开 Codex，就能在两边一起写。'],
    [piAgent, '在终端里重新打开 pi，就能在两边一起写。'],
    [grokAgent, '不开沙箱重新打开 Grok Build，就能在两边一起写。'],
  ])('is said so in Chinese ($agent)', (agent, words) => {
    speakChinese();
    expect(hintOf(agent)).toBe(words);
  });
});

describe('a device that is not set up for it yet', () => {
  it.each([
    [
      claudeNoShim,
      'Run rc-client shim install on mac-studio-office and start Claude Code again in a new terminal to write both there and here.',
    ],
    [
      codexNoDaemon,
      'Run rc-client codex setup on mac-studio-office and start Codex again without command-line options to write both there and here.',
    ],
    [
      piNoExtension,
      'Run rc-client pi setup on mac-studio-office and start pi again in the terminal to write both there and here.',
    ],
    [
      grokNoLeader,
      'Run rc-client grok setup on mac-studio-office and start Grok Build again without a sandbox to write both there and here.',
    ],
  ])('has the command to run on it, by its name ($agent)', (agent, words) => {
    expect(agent.attach_ready).toBe(false);
    expect(hintOf(agent)).toBe(words);
  });

  it('is said so in Chinese', () => {
    speakChinese();
    expect(hintOf(codexNoDaemon)).toBe(
      '在 mac-studio-office 上运行 rc-client codex setup，然后不带命令行选项重新打开 Codex，就能在两边一起写。',
    );
  });

  it('is not spoken of before its name is known', () => {
    expect(attachHint(claudeNoShim, undefined)).toBeNull();
    expect(attachHint(claudeAgent, undefined)).toBe(hintOf(claudeAgent));
  });
});

/** Their admin turns channels on: until then the shim delivers nothing, however the agent is started. */
describe('Claude Code on a plan with an admin', () => {
  const signedIn = (agent: AgentInfo, account: Partial<AgentAccount>): AgentInfo => ({
    ...agent,
    accounts: [{ provider: agent.agent, method: 'account', ...account }],
  });

  it.each(['team', 'enterprise'])('says who has to turn it on first (%s)', (plan) => {
    const admin = ' On a Team or Enterprise plan, an admin has to turn on channels first.';
    for (const agent of [claudeAgent, claudeNoShim]) {
      expect(hintOf(signedIn(agent, { plan }))).toBe(hintOf(agent) + admin);
    }
    speakChinese();
    expect(hintOf(signedIn(claudeAgent, { plan }))).toBe(
      '在新的终端窗口里重新打开 Claude Code，就能在两边一起写。Team 和 Enterprise 套餐要先由管理员打开频道（channels）。',
    );
  });

  it('is not said of a plan of one’s own, of a key, or of an agent that has no channels', () => {
    expect(hintOf(signedIn(claudeAgent, { plan: 'max' }))).toBe(hintOf(claudeAgent));
    expect(hintOf(signedIn(claudeAgent, { method: 'api_key', plan: 'team' }))).toBe(hintOf(claudeAgent));
    expect(hintOf(signedIn(codexAgent, { plan: 'team' }))).toBe(hintOf(codexAgent));
  });
});

describe('nothing to say', () => {
  it('is what an agent leaves that is not there, joins nothing, or says nothing of being ready', () => {
    expect(hintOf(null)).toBeNull();
    expect(hintOf({ ...codexAgent, attach: null })).toBeNull();
    expect(hintOf({ ...claudeAgent, attach_ready: undefined })).toBeNull();
  });
});

describe('over the field', () => {
  beforeEach(() => useDevices.setState({ devices: [...devices], loaded: true, error: null }));
  afterEach(() => {
    useDevices.setState({ devices: [], loaded: false });
    vi.restoreAllMocks();
  });

  const composer = (id: string, agent: AgentInfo, change: Partial<Session> = {}) => {
    const session = sessions.find((s) => s.session_id === id);
    if (!session) throw new Error(`no such mock session ${id}`);
    render(
      <Composer
        session={{ ...session, ...change }}
        agent={agent}
        deviceOnline
        queue={[]}
        question={null}
        sttEnabled={false}
        onSend={vi.fn().mockResolvedValue(undefined)}
        onAnswer={vi.fn().mockResolvedValue(undefined)}
        onSetOption={vi.fn()}
        onRemoveQueued={vi.fn()}
        onTakeover={vi.fn()}
        stopping={false}
        onStop={vi.fn()}
      />,
    );
  };

  const over = (): (string | null)[] =>
    [...document.querySelectorAll('.composer-note')].map((note) => note.textContent);

  it('names the computer the session is on', () => {
    composer('ses-attach', claudeNoShim);
    expect(over()).toEqual([attachHint(claudeNoShim, 'ci-runner-01')]);
  });

  it('has the command to type with no word of it cut at the end of a line', () => {
    linesEndInside('rc-client');
    composer('ses-attach', claudeNoShim);
    expect(document.querySelector('.composer-note .word-whole')).toHaveTextContent(/^rc-client$/);
    expect(over()).toEqual([attachHint(claudeNoShim, 'ci-runner-01')]);
  });

  it('is gone once the device has joined the terminal', () => {
    composer('ses-attach', claudeAgent, { control: 'shared' });
    expect(over()).toEqual([]);
  });
});
