/**
 * Signing out empties the tab.
 *
 * Closing the socket used to be the whole of it, which left the previous
 * account's transcripts, unsent messages, slash-command lists and question
 * drafts — including a field whose own placeholder says the value is not stored
 * — in memory until the page was reloaded. On a shared or unattended browser
 * the next person had all of it. A tab whose browser turns out to be signed in as
 * somebody else is emptied the same way, and then becomes theirs (`App`).
 *
 * This is the one place that knows the list. Every store that holds something
 * of an account's has a `reset()`; adding a store means adding it here.
 */
import { clearAppBadge } from '../push/appBadge';
import { useAnswers } from './answers';
import { useBoards } from './board';
import { useChat } from './chat';
import { useCommands } from './commands';
import { useConnectedApps } from './connectedApps';
import { useConnection } from './connection';
import { useDevices } from './devices';
import { useDictationJobs } from './dictationJobs';
import { useDrafts } from './drafts';
import { useFront } from './front';
import { useOutbox } from './outbox';
import { usePreferences } from './preferences';
import { useQuota } from './quota';
import { useSessions } from './sessions';
import { useStart } from './start';
import { useSuggestions } from './suggestions';
import { resetTerminals } from './terminal';
import { useUploads } from './uploads';
import { useUsers } from './users';

export function signOut(): void {
  // First, so nothing arriving over the socket writes into a store behind us.
  useConnection.getState().disconnect();
  useChat.getState().reset();
  useDictationJobs.getState().reset();
  useDrafts.getState().reset();
  // What was chosen for a session not started yet, and the start that is out.
  useStart.getState().reset();
  useOutbox.getState().reset();
  // A78: the files of its messages that are on their way.
  useUploads.getState().reset();
  useAnswers.getState().reset();
  useCommands.getState().reset();
  useSessions.getState().reset();
  useFront.getState().reset();
  useDevices.getState().reset();
  // A73: how much of each device's accounts is left.
  useQuota.getState().reset();
  useUsers.getState().reset();
  usePreferences.getState().reset();
  // A62: the task boards this tab heard of, which are the account's conversations in brief.
  useBoards.getState().reset();
  // A83: and the replies suggested in those conversations.
  useSuggestions.getState().reset();
  // A71: the apps connected to this account.
  useConnectedApps.getState().reset();
  // A38: the ids of this account's detached shells, so the next person in the
  // browser attaches to none of them.
  resetTerminals();
  // A47: the app's icon counted this account's sessions.
  clearAppBadge();
}
