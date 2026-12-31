# Interface cases

What the web app decides about its interface: which rows a conversation has and what each of them says,
which ring an agent's mark wears, what the last line, the field and the round button say, what a request
tells the person who decides on it. These files hold the questions and the answers it gives, apart from
its code, so that another app over the same protocol can be held to the same answers.

The files are written by `web/tests/interface/`, never by hand. Those tests fail where a file and the web
app disagree and name the case. When the web app is right, run this in `web/`:

    UPDATE_INTERFACE_CASES=1 npx vitest run tests/interface

## What holds for every file

```json
{
  "about": "One sentence.",
  "cases": [
    { "name": "what is special about it", "what goes in": "…", "what comes out": "…" }
  ]
}
```

- A file that asks several rules has a list for each of them, under the names given below. Every case in
  every list has a `name` of its own; only in `words.json` it takes the `args` to tell two of them apart. A
  test that fails says it.
- **What has nothing to say is not there.** A field marked `?` may be missing, and the table says what
  that means. No answer is `null`, and a flag marked `?` is only ever `true`. A list without the mark is
  always there, empty or not. (Inside a tool's `input` anything may be `null`: it is what an agent sent.)
- `session`, `events`, `event`, `agent`, `agents` and `diff` are the protocol's JSON (`protocol/PROTOCOL.md`),
  for the app's own decoders. They have the fields the answer turns on and the ids a decoder insists on;
  a field that is not there has the decoder's default.
- `tool_kind` is there whenever the kind matters.
- The keys of an `input` are in alphabetical order at every depth, capitals first. The card of a request
  lays unknown fields out in the order they came; an app whose dictionaries lose that order sorts them.
- Times are whole milliseconds since 1970, `now` is always given, and nothing reads a clock. Clock faces,
  days and dates are said **in UTC**.
- A block is named by the `seq` of the event that first made it, `first_seq ?? seq`. It is a number, and
  the only name of a block all apps share.
- An ordinary space stands where a system's formatter writes U+202F or U+00A0 ("3:50 PM"). Turn both into
  a space before you compare.
- A character nobody would see is written as an escape, `\u200b`, which the decoder resolves.
- `Words` are what is said, in both languages of the interface: `{ "en": "Thinking", "zh-Hans": "正在想" }`.
  An app may give the words of one language at a time.

### Sentences

A sentence with things in it comes out in its parts, because an app draws a file or a command in it in
another way than the words around it. This is `Sentence`:

| Field | Type | |
| --- | --- | --- |
| `template` | Words | The sentence with its gaps: `{a}`, `{b}`, `{n}`, `{more}`. The two languages may have the gaps in another order, or have no words around them. |
| `parts?` | object | What goes into the gaps. Missing: the template has none. |
| `parts.a?`, `parts.b?` | Thing | |
| `parts.n?`, `parts.more?` | Int | How many things there are, and how many besides the first. In `rows.json` both are always there, whether the template asks for them or not; to-dos are not counted and have 0 and -1. |
| `extras?` | list of `{ "text": Words, "bad"?: true }` | What follows the sentence, each behind a dot of its own; `bad` is drawn as a failure. |

And this is `Thing`:

| Field | Type | |
| --- | --- | --- |
| `name` | String | As the sentence calls it: a file's name, the first line of a command. |
| `whole?` | String | All of it, for a tooltip or a long press: the path, the command. It may be the same as `name`. Missing only in `requests.json`, where the card itself says it. |
| `described?` | Bool | The name is a sentence of the agent's own, "Run the tests", and not a command. |

The words of a sentence, filled in and with ` · ` before each extra, are what the web app draws, letter
for letter: a test that has only the text of its own can fill in the parts and compare.

## `rings.json`

`web/src/components/sessionRing.ts`: which ring an agent's mark wears.

| Field | Type | |
| --- | --- | --- |
| `session` | Session | Its `state` and its `activity` decide. |
| `online` | Bool | Whether its computer can be reached. |
| `ring` | String | `none`, `working`, `waiting` or `failed`. |

## `lines.json`

`web/src/features/sessions/activityLine.ts`: the second line of a session in the list.

| Field | Type | |
| --- | --- | --- |
| `session` | Session | |
| `online` | Bool | |
| `now` | Int | |
| `lead?` | `{ "tone": String, "text": Words }` | What comes first, in the colour of `tone`: `waiting` or `failed`. Missing: nothing does. |
| `text` | Words | The line itself. Empty in both languages where the lead says everything. |

## `input-history.json`

`web/src/stores/inputHistory.ts`: the inputs of a conversation, walked with Up and Down or picked from a list.

`lists`: which messages are inputs.

| Field | Type | |
| --- | --- | --- |
| `messages` | list of `{ "id", "text", "source" }` | The `user_message` blocks of the conversation itself, oldest first. |
| `queue` | list of `{ "id", "text" }` | What waits in its line, in its order. |
| `inputs` | list of String | The ids of the inputs, oldest first. |

`keys`: whether a press of Up or Down is the history's or the caret's.

| Field | Type | |
| --- | --- | --- |
| `key` | String | `up` or `down`. |
| `shown?` | Bool | The field holds an input exactly as the walk put it there. |
| `first?`, `last?` | Bool | The caret is on the first, on the last line as it is drawn, wrapped lines counted. |
| `end?` | Bool | It is behind the last letter. |
| `selected?` | Bool | Words are selected. |
| `modified?` | Bool | Shift, Option, Control or Command is held. |
| `goes` | String | `history` or `caret`. |

`walks`: what the field holds after each step. The history has a key by the rule above in every one of them.

| Field | Type | |
| --- | --- | --- |
| `inputs` | list of `{ "id", "text" }` | Oldest first; there are no older ones to load. |
| `field` | String | What it holds before the first step. |
| `steps[].do` | String | `older` (Up), `newer` (Down), `write` (the person changes the field to `words`), `take` (the input `id` is picked from the list), `send`, or `leave` (the conversation is left). |
| `steps[].used?` | Bool | The key was the history's. Missing: it goes on to the caret. |
| `steps[].field` | String | What the field holds then. |

## `app-commands.json`

`web/src/features/chat/appCommands.ts`: the slash commands the app has itself, beside the device's
(`docs/DESIGN.md` § "The composer").

`commands`: the app's own, in the order they are listed.

| Field | Type | |
| --- | --- | --- |
| `name` | String | What is typed behind the slash. |
| `does` | String | The control it opens: `resume`, `new`, `model`, `effort`, `speed`, `permissions` or `rename`. |
| `argument?` | Words | The placeholder for what may stand behind it. Missing: words behind it change nothing. |
| `description` | Words | What the row says. |

`terminalOnly` is a list of String: names that mean something only in a terminal.

`lists` says which rows a draft offers, `sends` where it goes when it is sent, and `turns` what then
happens to a command of the device's while a turn runs (`protocol/PROTOCOL.md` § 8, rule 32).

| Field | Type | |
| --- | --- | --- |
| `can` | list of String | What this conversation has a control for, by the names of `does`. |
| `device` | list of String | The names of the device's commands, in its order. |
| `aliases?` | object | Other names of those, by the name. |
| `draft` | String | What the field holds. |
| `rows` | list of String | `lists`: the names that are offered, in their order. |
| `goes` | String | `sends`: `app` (a control opens, nothing is sent), `device` (`session.command`), `terminal` (nothing is sent, and the app says that it works only in the terminal) or `message` (`session.send`). |
| `does?` | String | With `app`: which control. |
| `runs?` | String | With `device`: the `name` that is sent. |
| `argument?` | String | With `app` and `device`: the words behind it, trimmed. |

`turns`:

| Field | Type | |
| --- | --- | --- |
| `anytime?` | Bool | The device answers the command itself (`Command.anytime`). Missing: it does not. |
| `running` | Bool | A turn is under way. |
| `queues` | Bool | The agent lists `queue_commands`. |
| `editing?` | Bool | The field holds an entry taken out of the queue. Missing: it does not. |
| `interrupts?` | Bool | It is sent with what stops the turn. Missing: with Send. |
| `goes` | String | `now` (`session.command`), `queue` (`session.send` with `mode: "queue"`, and `queue_ts` for an edit), `interrupt` (`session.send` with `mode: "interrupt"`) or `refused` (nothing is sent, the words stay, and the app says `commands.whileRunning`). |

## `words.json`

`web/src/strings.ts` and `web/src/strings.zh-Hans.ts`: every key of the groups `list`, `quota`, `steps`,
`bar`, `subagents`, `compose`, `approvals`, `start` and `labels.option`.

| Field | Type | |
| --- | --- | --- |
| `name` | String | The key, by its path in the web's table: `steps.now.shell`. All that follows `labels.option.` is the name the device sends, dots and spaces included. |
| `args?` | list of String and Int | What a key takes that takes something, in its order. Such a key comes once for each set of them. Missing: the key is plain words. |
| `words` | Words | A gap such as `{a}` stays in it. |

## `table.json`

The same two files: the plain words of every other group the apps share, to hold an app's own words to. There
is no rule in them and nothing to ask, so the file has no cases.

| Field | Type | |
| --- | --- | --- |
| `words` | object | Every key that is plain words, by its path, with its Words: `"nav.devices": { "en": "Devices", "zh-Hans": "设备" }`. A list has a key for each place in it, from 0: `pairing.manualSteps.0`. |
| `functions` | list of String | The keys that take something, by their paths only. |

Both are in the order of the web's table. What only the web app says is left out: `connect` and
`connectedApps`.

Plain words that stand under the same path in an app's own table have to be these, in both languages. An app may
do without some of the keys. Where it has to say something else, its test names the key and says why.

## `names.json`

Small rules that give a thing its name. Every list has its own fields.

`stepKinds` (`web/src/lib/steps.ts`, `stepKind`): what kind of step a tool call is.

| Field | Type | |
| --- | --- | --- |
| `toolKind?` | String | The protocol's `tool_kind`. Missing: the event has none. |
| `kind` | String | `shell`, `read`, `edit`, `write`, `search`, `web`, `tool`, `subagent` or `todo`. |

`stepObjects` (`stepObject`): what a step was done to, in few words.

| Field | Type | |
| --- | --- | --- |
| `kind` | String | As above. |
| `title` | String | The title the device gave the step, or the whole command. |
| `tool?` | String | The tool's name, for a title that says nothing. |
| `object` | String | |

`nowPhrases` (`nowPhrase`): what an agent is doing to it right now.

| Field | Type | |
| --- | --- | --- |
| `kind`, `object` | String | |
| `phrase` | Words | |

`filesNamed` (`web/src/lib/filesNamed.ts`): a title that counts files, "src/a.py +2 more", taken apart.

| Field | Type | |
| --- | --- | --- |
| `kind`, `title` | String | |
| `input?` | object | What the tool was given. |
| `diff?` | Diff | |
| `first` | String | The first file's path, or the whole title. |
| `more` | Int | How many files there are besides. |
| `text` | Words | `andMore(first, more)`: the two in words. |

`fileBadges` (`web/src/lib/fileBadge.ts`): the letters a file's kind is known by.

| Field | Type | |
| --- | --- | --- |
| `file` | String | A name or a path, perhaps with a line number. |
| `badge` | String | One to three characters. |

`optionLabels` (`web/src/lib/optionLabel.ts`): the name of a choice a device offers.

| Field | Type | |
| --- | --- | --- |
| `label` | String | As the device sends it. |
| `text` | Words | |

`defaultModels` (`defaultModelLabel`): the name of the model an agent runs where nobody chooses.

| Field | Type | |
| --- | --- | --- |
| `label` | String | As the device sends it. |
| `text` | Words | |

`listTimes` (`web/src/lib/format.ts`, `listTime`): when a row of a list last moved.

| Field | Type | |
| --- | --- | --- |
| `at`, `now` | Int | |
| `text` | Words | |

`timesAgo` (the same file, `relativeAgo`): how long ago something was, as a sentence tells it. A unit counts
once it is full: 59 minutes and 40 seconds are "59m ago", and nothing is ever "60m ago".

| Field | Type | |
| --- | --- | --- |
| `at`, `now` | Int | |
| `text` | Words | |

`filePaths` (`web/src/features/chat/filePath.ts`, `filePath`): whether a piece of code in a reply is a file.

| Field | Type | |
| --- | --- | --- |
| `text` | String | What stands between the code marks. |
| `file?` | `{ "path": String, "line": String }` | `line` is as it was written, `:42` or `#L42`, or empty. Missing: it is no file. |

`filePathsIn` (the same): every file a reply names, in order, one named twice twice.

| Field | Type | |
| --- | --- | --- |
| `markdown` | String | |
| `paths` | list of String | |

`shortPaths` (`web/src/features/chat/shortPath.ts`): what a file is called among others.

| Field | Type | |
| --- | --- | --- |
| `path` | String | |
| `among` | list of String | The files named beside it, itself among them. |
| `short` | String | |

## `rows.json`

`cases` (`web/src/features/chat/timelineRows.ts`, `limitStop.ts`, `turnUnderWay.ts`, `requestAtEnd.ts`,
`stepWords.ts`): what the transcript draws of a conversation, row by row, before a long run is cut.

| Field | Type | |
| --- | --- | --- |
| `events` | list of SessionEvent | Applied to an empty timeline one after another, as the answer to `session.subscribe` is. One of a kind that is not in the protocol, from a newer device, changes nothing here or in `now.json`. |
| `sending?` | list of `{ "id": String, "text": String }` | Messages this app has sent and the device has not echoed yet, oldest first. |
| `detail` | String | `simple` or `detailed`. |
| `turn?` | `{ "since"?: Int }` | The turn under way, and when it began by the device's clock. Without `since` there is one and the device does not say since when. Missing: no turn is under way. |
| `opened?` | list of Int | The steps the reader has opened, which then stay where they are while they run. |
| `now` | Int | |
| `rows` | list of Row | |
| `endsWithRequest` | Bool | Whether the last thing drawn is the card of a request that waits, so that the last line need not say so again (`requestAtEnd` in `now.json`). |

A Row has a `kind`:

| `kind` | Other fields | |
| --- | --- | --- |
| `item` | `seq`: Int | A block with a row of its own: a message, a reply, a card, a notice, the output of a command. |
| `item` | `request`: String | The same of a message in `sending`, by its `id`. |
| `steps` | `seq`: Int | The first step's. The row keeps it as more steps join. |
| | `group`: String | `think`, `change`, `shell`, `read`, `search`, `web`, `tool`, `subagent` or `todo`. |
| | `steps`: list of Step | One or more. Step is `{ "seq": Int, "inside"?: list of Step }`; what is `inside` is what a sub-agent did, blocks that are no steps included. |
| | `says`: Sentence | The row's line. |
| | `underWay?`: Bool | The agent is at this step now: the line says what it is doing, and its one extra is the time it has taken so far, from the first second on. |
| `limit` | `seq`: Int | A turn the usage limit ended, all of it in one row. The first block's. |
| | `errors`: list of Int | What the agent said of the limit. |
| | `end`: Int | The end of the turn. |
| | `resumes`: list of Int | The times the device set to go on at. |
| | `says`: Words | |

A thought without a `duration_ms` is timed by its events, from the `ts` of the first to the `ts` of the
last, if the first one was seen: its `first_seq` is missing or its own `seq`.

`folds` (`web/src/features/chat/foldRows.ts`): a long run of steps, cut down to its end. The rows are those of
the events at `simple` with no turn under way.

| Field | Type | |
| --- | --- | --- |
| `events` | list of SessionEvent | |
| `reader` | object | |
| `reader.atLatest` | Bool | Whether the reader is at the end of the transcript. |
| `reader.cuts` | list of Int | The `cuts` that were drawn last; empty the first time. |
| `reader.opened` | list of Int | Steps whose details are open, or whose row's list is. |
| `reader.whole` | list of Int | The marks of the runs the reader asked to see whole. |
| `rows` | list of Row | A row of steps has only its `kind` and `seq` here. One more kind is `earlier`, below. |
| `cuts` | list of Int | For each run the first step after the cut, in order. |

| `kind` | Other fields | |
| --- | --- | --- |
| `earlier` | `seq`: Int | The line that stands for the beginning of a run: where the run begins. |
| | `count`: Int | How many steps, not rows, it stands for. |
| | `open`: Bool | The reader asked for them, and they follow this line. |
| | `mark`: Int | The step to put into `whole` to open the run, or to take out of it to close it. |
| | `says`: Words | |

`turns` (`turnUnderWay.ts`, `turnSince`): whether a turn is under way.

| Field | Type | |
| --- | --- | --- |
| `session` | Session | |
| `online` | Bool | |
| `turn?` | `{ "since"?: Int }` | As `turn` above. |

## `now.json`

`web/src/features/chat/currentActivity.ts` and `StatusLine.tsx`: the last line of a conversation.

| Field | Type | |
| --- | --- | --- |
| `events` | list of SessionEvent | As in `rows.json`. |
| `session` | Session | |
| `online` | Bool | |
| `device?` | String | The computer's name. Missing: not known. |
| `requestAtEnd?` | Bool | The card of a request that waits stands right above the line. |
| `lostSince?` | Int | When this app lost its connection, after which no time is counted. |
| `now` | Int | |
| `line?` | Line | Missing: there is no line at all. |

Line:

| Field | Type | |
| --- | --- | --- |
| `ring` | String | As in `rings.json`. |
| `faded?` | Bool | The computer is offline, and the agent's mark is drawn faded. |
| `heard` | Words | What a screen reader is told when it changes. It goes by the session, not by the step. |
| `says?` | Sentence | What is drawn. Missing: nothing is, the line is only heard. |
| `time?` | Words | How long the step has taken so far, drawn after the words. |

## `quota.json`

`web/src/stores/quota.ts`, `web/src/features/chat/quotaRings.ts` and `quotaText.ts`: what an account has left.

| Field | Type | |
| --- | --- | --- |
| `agents` | list of AgentInfo | As `device.agents` answers. |
| `agent?` | String | The agent of the conversation beside the list, whose accounts come first. |
| `now` | Int | |
| `accounts` | list of Account | What is kept of the answer, in its order. |
| `rings` | list of `{ "account": Int, "windows": list of Arc }` | At most three. `account` is the place in `accounts`, from 0. The first window is drawn outside. |
| `spoken?` | Words | The rings in words. Missing: there are none, and nothing is drawn. |
| `panel` | list of Section | The panel the rings open. Empty: it says `quota.none`. |

| Of | Field | Type | |
| --- | --- | --- | --- |
| Account | `agent`, `provider`, `method` | String | As the device sends them. |
| | `plan?`, `tier?`, `error?` | String | |
| | `windows` | list of `{ "minutes": Int, "scope"?: String, "left": Double, "resetsAt"?: Int }` | `left` runs from 1, untouched, to 0, used up; compare it with a tolerance. |
| Arc | `minutes`, `left` | Int, Double | As they are at `now`: a window whose time to reset has passed is whole again. |
| | `percent` | Int | What is left, rounded as it is drawn and said. |
| | `level` | String | `plenty`, `low` or `last`: the colour. |
| Section | `account` | Int | The place in `accounts`. |
| | `note?` | Words | What stands behind the agent's name. |
| | `failed?` | Bool | The account could not be read: `quota.failed` stands under its name. |
| | `windows` | list of `{ "facts": list of Words, "percent": Int, "level": String }` | A line for each window, its facts with dots between them. |

## `composer.json`

`cases` (`web/src/features/chat/composerState.ts`): what the field says and what its round button does.

| Field | Type | |
| --- | --- | --- |
| `session` | Session | |
| `agent?` | AgentInfo | Missing: the device has not said what its agents can do. |
| `online` | Bool | |
| `answering` | Bool | A question waits for this field. |
| `editing` | Bool | The field holds a message that was taken out of the queue. |
| `drafted` | Bool | The field or the files hold something to send. |
| `ready` | Bool | What is held can go now. |
| `placeholder` | Words | What the empty field says. |
| `fieldName` | Words | What a screen reader calls the field. |
| `button` | `{ "action": String, "tone": String, "disabled": Bool }` | `action` is `send`, `answer` or `stop`; `tone` is `ink` or `quiet`. |
| `mayStop` | Bool | The device can end the turn under way. |
| `mayTakeOver` | Bool | The device can take the session over from its terminal. |
| `takesFiles` | Bool | Files reach the agent. |
| `maySet` | list of String | Which of `model`, `permission_mode`, `effort` and `speed` can be changed here, in that order. |

`refused` (`web/src/stores/returned.ts`): what a draft holds once a send that was refused is back in it. Nothing in
it is written over.

| Field | Type | |
| --- | --- | --- |
| `words` | String | What the draft holds, in the field or set aside. |
| `returned?` | String | What refused sends brought back before, as the draft remembers it. Missing: nothing. The words may have been changed since. |
| `files` | Int | How many files the draft holds. |
| `send` | `{ "words": String, "files": Int, "command"?: true }` | What was sent and refused. `command`: it was a slash command, which whoever sent it knows. |
| `then` | `{ "words": String, "returned"?: String, "files": Int, "too_many"?: true }` | The draft after it. `too_many`: some files of the send were left out, and that is said (`compose.attachTooMany`). |

A send with neither words nor files changes nothing. For any other:

- What came back before is **there** where `words` is `returned`, or begins with it and an empty line (`\n\n`). The
  **rest** is what follows that, or all of `words` where nothing is there. A rest of blanks alone is none.
- The words of the send go behind what is there, and `then.returned` is the two of them. The rest goes behind that.
  Between any two of the three stands one empty line, and a piece that is empty brings none.
- A command goes behind the rest instead, where there is one: in front of it, the next Send would run the command
  with the rest for its argument. `returned` stays as it was then.
- Any other send goes in front of what is there where that begins with `/`, a command that came back, and
  `then.returned` is the two in that order. Another command goes behind it.
- The draft keeps all of its files, and as many of the send's join them as fit, up to eight. Which place they take,
  the numbers do not say: in front of the newer ones, and behind those that came back before where something is
  there.

`reason` (`changesReturned` in `web/src/stores/returned.ts`): whether the line that says why a send was refused still
stands over the field after a change to the words in it. It goes with the first change to what came back.

| Field | Type | |
| --- | --- | --- |
| `returned?` | String | What refused sends brought back in front, as the draft remembers it: `then.returned` of `refused`. Missing: nothing. |
| `command?` | String | What a refused slash command brought back behind newer words. `refused` leaves `returned` as it was then, so the draft remembers this by itself; two that stand right behind one another are one text, with the empty line between them. Missing: none. |
| `field` | String | What the field says before the change. |
| `next` | String | What it says after it. |
| `stays` | Bool | The reason still stands there. |

- `returned` is changed where `field` begins with it and `next` does not. Whatever is written on right behind it, on the
  same line or further down, is no change, and what is in front of it is one.
- `command` is changed where a line of `field` begins with it and no line of `next` does. So it may move with the newer
  words in front of it.
- Where neither is changed the reason stays, also where nothing came back or it had been changed before: a line that is
  there then is about something else, such as a file that could not be read.
- Compare UTF-16 units or code points, and not the signs a reader sees: a skin tone behind a thumb is something
  written on, though the two are drawn as one sign.

## `patches.json`

`lines` (`web/src/features/chat/blocks/patchLines.ts`): the lines of a patch.

| Field | Type | |
| --- | --- | --- |
| `patch` | String | |
| `lines` | list of Line | |
| `drawn?` | list of Line | What a patch in a reply is drawn as, all of its files in one (`drawnLines`). Missing: the same as `lines`. |
| `count` | `{ "additions": Int, "deletions": Int }` | Said as `+3 −1`, with U+2212. |

Line is `{ "kind": String, "text": String, "fate"?: String }`. `kind` is `add`, `del`, `same`, `gap` (what a patch
leaves out, with what the next lines are in for its text), `file` (another file begins) or `moved` (where a
file goes). `fate` is `new` or `deleted`, of a `file` line only.

`files` (`web/src/features/chat/blocks/changedFiles.ts`): a change as the files it is to, a card for each.

| Field | Type | |
| --- | --- | --- |
| `diff` | Diff | |
| `others` | Int | How many files the step is about besides the one `diff` names. |
| `files` | list of File | |

| Of File | Type | |
| --- | --- | --- |
| `path` | String | |
| `folder` | String | Where it is, for one of several. Empty for a file alone, and for one in no folder. |
| `fate?` | String | `new` or `deleted`. |
| `movedTo?` | String | Where the change moves it. |
| `count?` | `{ "additions": Int, "deletions": Int }` | Missing: the patch was cut in this file, and nobody knows. |
| `others?` | Int | How many more files the lines are of, from a device that does not say where each begins. |
| `lines` | list of Line | |

`asked` (`askedChange` in the same file): the same of a request, which a person decides on, so nothing of the
patch is left out in silence.

| Field | Type | |
| --- | --- | --- |
| `diff`, `others`, `files` | | As above. What is in `unread` is no file, no line of one, and in no count. |
| `unread?` | String | What no card of a file shows, as it came: under the cards, in a block like a command's. Missing: they have it all. |

Where no file can be read out of the patch, `unread` is all of it. Else it is, in their order and without the
empty lines at their end, what the patch says of a file that no card shows (`splitUndrawn` in `patchLines.ts`):

- **Git's heading of a file**: a line that begins with `diff ` and those right under it that begin with a small
  letter, up to the next `diff `. Where no line of the file stands under it (one that begins with `-`, `+`, a
  space or `@@`), all of the heading. Else its first line with those that begin with `old mode `, `new mode `,
  `rename `, `copy `, or `new file mode ` and another mode than `100644`; without any of them, nothing.
- **A line that begins with `Binary files `.**
- **A line that begins with `GIT binary patch`**, with all after it up to where the next file begins: a line that
  begins with `diff `, one with `--- ` right over one with `+++ `, or one of a hunk (`@@`).

The cards are drawn from the lines that are left. A line of a file that says such a thing has a sign before it,
and stays a line. A character nobody would see is left in `unread`, and drawn as the card draws one in a command
(`runs` in `requests.json`). A step of a conversation does not say `unread`: it is drawn as `files`.

`inputs` (`web/src/features/chat/blocks/stepInput.ts`): what the details of a step show of what its tool was given.

| Field | Type | |
| --- | --- | --- |
| `event` | SessionEvent | A tool call. |
| `notes?` | list of String | Words that need no box: what it is for, the folder it ran in, what kind of agent it is given to. |
| `command?` | String | |
| `prompt?` | String | A sub-agent's brief. |
| `todos?` | list of `{ "text": String, "done": Bool }` | |
| `rest?` | object | Everything else, as it was sent. |

## `requests.json`

`web/src/features/chat/cards/`, and `ApprovalCard.tsx`, `PlanCard.tsx` and `QuestionCard.tsx` in `blocks/` beside it.

`approvals`: what an agent wants to do, on the card a person decides on.

| Field | Type | |
| --- | --- | --- |
| `event` | SessionEvent | An approval. |
| `who` | String | The agent, by the name the app has for it. |
| `cwd?` | String | The session's folder. |
| `card` | Card | |
| `told?` | Told | The line the card closes to. Missing: it still waits. |

Card, from top to bottom. A text an agent wrote is here as it came; the card draws it by the rule of `visible`,
below.

| Field | Type | |
| --- | --- | --- |
| `kind` | String | A step's kind (`names.json`), or `access`. |
| `lead?` | Words | The small line over the title: who wants to do what. Only with a `reason`. |
| `reason?` | String | The agent's own words, which are the title then. |
| `title?` | Sentence | The title where there is no reason. |
| `command?` | String | The whole command, as it will run. |
| `access?` | list of Sentence | The access asked for, a line for each part. |
| `inFull?` | Sentence | The line under these: the thing in full, or how many files a change is to. |
| `change?` | Diff | The change it would make, drawn as `asked` in `patches.json` is. |
| `others?` | Int | How many files there are besides the first; they go into `changedFiles` with `change`. Missing: none. |
| `notes?` | list of `{ "says": Sentence, "warning"?: Bool }` | What makes it more than it looks. |
| `fields?` | list of `{ "name": String, "text": String }` | What it was given that the card has no words for. |
| `cut?` | Bool | The device cut the request: the card says `approvals.cut` and offers all of it. |
| `folder?` | String | Where it would happen: the folder the request names, or else the session's, with `~` for a home folder. |
| `details?` | Bool | Something is left out that makes no difference, so the input is offered as it came. |
| `buttons?` | list of `{ "id": String, "label": Words, "style": String }` | In the order they are drawn. Missing: the event of this case offers none, or it no longer waits. |

Told, the parts of one line with ` · ` between them:

| Field | Type | |
| --- | --- | --- |
| `ending` | String | `allowed`, `refused`, `chosen`, `answeredByMe`, `answered`, `byTerminal`, `byPolicy` or `expired`: the icon. |
| `how` | Words | "You allowed". |
| `what?` | Sentence | What was asked for. An access may have many parts: all of them are in the words, their paths too. |
| `choice?` | Words | The option that was taken, where the words before it do not say it. |

`plans`: a plan to approve.

| Field | Type | |
| --- | --- | --- |
| `event`, `who` | | As above. |
| `lead` | Words | |
| `title?` | String | Missing: the plan opens with it, or it has none. |
| `folded?` | Bool | The plan is long and is folded at first. |
| `cut?` | Bool | The device cut the plan: the card says so (`chat.planTruncated`). |
| `buttons?` | | As above. |
| `told?` | `{ "ending", "how", "title"?: String, "choice"?: Words }` | |

`questions`: a question to answer.

| Field | Type | |
| --- | --- | --- |
| `event`, `who` | | As above. |
| `lead` | Words | |
| `told?` | `{ "ending", "how", "answers"?: Words, "about": Words }` | `about` is the question, or how many there were. |
| `picked?` | list of `{ "question": String, "options": list of String }` | Once it is answered: the options that were picked, by their ids. |

`commands` (`cards/shellCommand.ts`): a command inside the call of a shell.

| Field | Type | |
| --- | --- | --- |
| `command` | String | |
| `cut?` | Bool | The device cut it. |
| `bare` | String | The command somebody is asked about (`bareCommand`). |
| `ran` | String | The same of one that has run (`commandThatRan`), whether it was cut or not. |

`joined` (`joinWords`): a command that came as its words.

| Field | Type | |
| --- | --- | --- |
| `words` | list of String | |
| `command` | String | |

`access` (`cards/accessAsked.ts`): what Codex asks for when it asks for access.

| Field | Type | |
| --- | --- | --- |
| `permissions` | any JSON | |
| `access?` | list of Sentence | Missing: it has a part there are no words for, and all of it is laid out as it came. |

`edits` (`cards/editPatch.ts`): the change an edit would make.

| Field | Type | |
| --- | --- | --- |
| `path` | String | |
| `input` | object | What the tool was given. |
| `cut?` | Bool | The device cut it. |
| `change?` | Diff | Missing: there is no change to draw. |

`visible` (`cards/visibleText.ts`): a text in which nothing is hidden.

| Field | Type | |
| --- | --- | --- |
| `text` | String | |
| `runs` | list of `{ "text": String, "hidden"?: Bool }` | `hidden`: `text` is the name of a character nobody would have seen, `U+200B`. |
