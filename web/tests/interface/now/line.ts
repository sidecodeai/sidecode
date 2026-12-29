/** The last line of a conversation, as `now.json` has it. */
import { createElement } from 'react';
import { currentActivity } from '../../../src/features/chat/currentActivity';
import { RequestAtEndContext } from '../../../src/features/chat/requestAtEnd';
import { StatusLine } from '../../../src/features/chat/StatusLine';
import { nowWords, thingOf, toolKindOf } from '../../../src/features/chat/stepWords';
import { turnSince, turnUnderWay } from '../../../src/features/chat/turnUnderWay';
import type { Device, Session, SessionEvent, ToolCallEvent } from '../../../src/protocol/types';
import { useConnection } from '../../../src/stores/connection';
import { useDevices } from '../../../src/stores/devices';
import { applyEvents, emptyTimeline, type TimelineState } from '../../../src/stores/timeline';
import { plainSpaces, type Words } from '../bothLanguages';
import { atTime, onPage } from '../drawn';
import { asDrawn, sentence, type Sentence } from '../sentences';

export interface Conversation {
  readonly name: string;
  readonly events: readonly SessionEvent[];
  readonly session: Session;
  readonly online: boolean;
  readonly device?: string;
  readonly requestAtEnd?: true;
  readonly lostSince?: number;
  readonly now: number;
}

interface Page {
  readonly ring: string;
  readonly faded: boolean;
  readonly heard: string;
  /** Null where the line is only heard. */
  readonly shown: string | null;
  readonly time: string | null;
}

export function lineAtEnd(conversation: Conversation): object {
  const { events, session, online, device, requestAtEnd = false, lostSince = null, now } = conversation;
  const timeline = applyEvents(emptyTimeline(), events);
  useDevices.setState({ devices: device === undefined ? [] : [{ device_id: session.device_id, name: device } as Device] });
  useConnection.setState({ lostSince });
  try {
    const line = createElement(StatusLine, { session, deviceOnline: online, timeline });
    const pages = atTime(now, () =>
      onPage(createElement(RequestAtEndContext.Provider, { value: requestAtEnd }, line), read),
    );
    const { en, 'zh-Hans': chinese } = pages;
    if (en === null || chinese === null) return {};
    const both = (of: (page: Page) => string | null): Words => ({ en: of(en) ?? '', 'zh-Hans': of(chinese) ?? '' });
    return {
      line: {
        ring: en.ring,
        faded: en.faded ? true : undefined,
        heard: both((page) => page.heard),
        says: en.shown === null ? undefined : saying(both((page) => page.shown), stepOf(session, online, timeline)),
        time: en.time === null ? undefined : both((page) => page.time),
      },
    };
  } finally {
    useDevices.setState({ devices: [] });
    useConnection.setState({ lostSince: null });
  }
}

/** The line on the page, or null where there is none. */
function read(page: Element): Page | null {
  const line = page.querySelector('[data-ring]');
  if (line === null) return null;
  const words = line.querySelector('.status-words')?.cloneNode(true) as Element | undefined;
  const time = words?.querySelector('.status-time') ?? null;
  time?.remove();
  for (const unseen of words?.querySelectorAll('.sr-only') ?? []) unseen.remove();
  return {
    ring: line.getAttribute('data-ring') ?? '',
    faded: line.querySelector('[data-faded]') !== null,
    heard: line.querySelector('[aria-live="polite"]')?.textContent ?? '',
    shown: words === undefined ? null : plainSpaces(words.textContent ?? ''),
    time: time?.textContent ?? null,
  };
}

/** The tool call the agent is at now, if it is at one. */
function stepOf(session: Session, online: boolean, timeline: TimelineState): ToolCallEvent | undefined {
  if (session.state !== 'running') return undefined;
  const turn = turnUnderWay(timeline, turnSince(session, online));
  const activity = turn && currentActivity(timeline, turn);
  return activity?.kind === 'tool' ? activity.call : undefined;
}

/** What is drawn, with the thing a step is done to taken out of it. */
function saying(drawn: Words, step: ToolCallEvent | undefined): Sentence {
  if (step === undefined) return { template: drawn };
  const kind = toolKindOf(step);
  const thing = thingOf(kind, step);
  const said = sentence(() => {
    const template = nowWords(kind, thing);
    return { template, parts: template.includes('{a}') ? { a: thing } : undefined };
  });
  return asDrawn(said, drawn);
}
