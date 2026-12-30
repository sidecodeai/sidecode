/** Older inputs of a conversation, read from its device in the pages its transcript is read in. */
import { useChat } from '../../stores/chat';
import { inputsOf, type PastInput } from '../../stores/inputHistory';

/** The most pages that are read at a time. One turn of an agent can fill several without a word of the person's. */
export const OLDER_PAGES = 10;

const chatOf = (key: string) => useChat.getState().sessions[key];

/** The inputs of the conversation that are at hand, oldest first. */
export function inputsAtHand(key: string): PastInput[] {
  const chat = chatOf(key);
  return chat === undefined ? [] : inputsOf(chat);
}

/** Whether there may be older ones than those. */
export const hasOlderInputs = (key: string): boolean => chatOf(key)?.historyHasMore === true;

const isReading = (key: string): boolean => chatOf(key)?.historyLoading === true;

/** Once the page of the conversation that is on its way has come or failed, whoever asked for it. */
const pageRead = (key: string): Promise<void> =>
  new Promise((resolve) => {
    const stop = useChat.subscribe(() => {
      if (isReading(key)) return;
      stop();
      resolve();
    });
  });

/**
 * Reads older pages until what is looked for is among them, there are none or as many were read as one
 * search may. Resolves to false if one could not be read.
 */
export async function readOlderInputs(key: string, isFound: () => boolean): Promise<boolean> {
  for (let page = 0; page < OLDER_PAGES; page += 1) {
    while (isReading(key)) await pageRead(key);
    if (isFound() || !hasOlderInputs(key)) return true;
    if (!(await useChat.getState().loadOlder(key))) return false;
  }
  return true;
}
