/** The panel the rings open, read off the page section by section. */
import { createElement, createRef } from 'react';
import { QuotaPanel } from '../../../src/features/chat/QuotaPanel';
import type { DeviceReading, QuotaAccount } from '../../../src/stores/quota';
import { agentLabel } from '../../../src/strings';
import type { Words } from '../bothLanguages';
import { onPage } from '../drawn';

interface Line {
  readonly facts: readonly string[];
  readonly percent: number;
  readonly level: string | null;
}

interface Section {
  readonly agent: string;
  readonly note: string;
  readonly failed: boolean;
  readonly windows: readonly Line[];
}

/** The section of each account the panel has. `accounts` are the ones it should have, in its order. */
export function panelDrawn(reading: DeviceReading, agent: string | null, accounts: readonly QuotaAccount[]): object[] {
  const panel = createElement(QuotaPanel, {
    id: 'panel',
    anchor: createRef<HTMLButtonElement>(),
    align: 'end',
    deviceId: 'd',
    reading,
    agent,
    online: true,
    failed: false,
    onClose: () => undefined,
  });
  const { en, 'zh-Hans': chinese } = onPage(panel, (page) =>
    [...page.ownerDocument.querySelectorAll('.quota-account')].map(sectionOf),
  );
  const names = en.map((section) => section.agent).join();
  if (names !== accounts.map((account) => agentLabel(account.agent)).join()) throw new Error(`The panel has ${names}`);
  return en.map((section, i) => inBothLanguages(section, chinese[i] as Section));
}

const textOf = (element: Element | null): string => element?.textContent ?? '';

const sectionOf = (section: Element): Section => ({
  agent: textOf(section.querySelector('h3 > span:last-of-type')),
  note: textOf(section.querySelector('h3 > small')),
  failed: section.querySelector('p.quota-left-line') !== null,
  windows: [...section.querySelectorAll('div.quota-left-line')].map(lineOf),
});

const lineOf = (line: Element): Line => ({
  facts: [...line.querySelectorAll('.facts > span')].map(textOf),
  percent: parseInt(line.querySelector<HTMLElement>('.quota-bar > i')?.style.width ?? '', 10),
  level: line.querySelector('.quota-bar')?.getAttribute('data-level') ?? null,
});

function inBothLanguages(en: Section, chinese: Section): object {
  const said = (text: string, other: string | undefined): Words => ({ en: text, 'zh-Hans': other ?? '' });
  return {
    note: en.note === '' ? undefined : said(en.note, chinese.note),
    failed: en.failed || undefined,
    windows: en.windows.map(({ facts, percent, level }, i) => ({
      facts: facts.map((fact, j) => said(fact, chinese.windows[i]?.facts[j])),
      percent,
      level,
    })),
  };
}
