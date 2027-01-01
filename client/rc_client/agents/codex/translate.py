"""Translate Codex app-server notifications and rollout rows into events.

Live notifications use camelCase field names; rollout records on disk use
snake_case and PascalCase item types. Both are normalised into one shape here
so a single mapping table covers live sessions and mirrored terminal ones.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from ...models import now_ms
from ...sessions.limits import codex_turn_limit
from ..base import COMPACTION_NOTICE, Emit
from ..paths import named, within
from .changes import change_fields, file_changes
from .reads import files_read

_SNAKE = re.compile(r"_([a-z0-9])")
MAX_OUTPUT_CHARS = 200_000
MAX_ERROR_CHARS = 2000
# How much of the end of a known output is looked for in a later look at it.
OUTPUT_PROBE = 200
# The longest item, as JSON, that is left to the next client while it is under way. A patch can hold
# whole files; it comes whole with its end.
MAX_LEFT_CHARS = 64 * 1024

_TOOL_KIND_BY_ITEM = {
    "commandExecution": "shell",
    "fileChange": "edit",
    "mcpToolCall": "mcp",
    "dynamicToolCall": "other",
    "webSearch": "web",
    "subAgentActivity": "subagent",
    "collabAgentToolCall": "subagent",
    "imageView": "read",
    "imageGeneration": "other",
    "functionCallOutput": "other",
    "sleep": "other",
}
# Items that are a state change rather than work: a terminal draws a banner for
# each, so the apps get the one-line `notice` that says the same thing (A27).
_NOTICES = {
    "contextCompaction": COMPACTION_NOTICE,
    "enteredReviewMode": "Review started",
    "exitedReviewMode": "Review finished",
}
_STATUS_MAP = {
    "inProgress": "running",
    "completed": "succeeded",
    "failed": "failed",
    "declined": "cancelled",
}


def camel(name: str) -> str:
    return _SNAKE.sub(lambda match: match.group(1).upper(), name)


# Values under these keys are user data, not protocol structure: the `changes`
# map is keyed by file path and `arguments` by a tool's own parameter names, so
# camelCasing them would rewrite the paths and arguments we display.
_OPAQUE_KEYS = frozenset({"changes", "arguments", "input", "result", "env", "answers"})


def normalise(value: Any) -> Any:
    """Recursively camelCase structural dict keys so both record shapes match."""
    if isinstance(value, dict):
        return {
            camel(str(key)): (item if str(key) in _OPAQUE_KEYS else normalise(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [normalise(item) for item in value]
    return value


def item_type(item: dict[str, Any]) -> str:
    raw = str(item.get("type") or "")
    return raw[:1].lower() + raw[1:] if raw else ""


def text_of(content: Any) -> str:
    """The plain text of an item's `content`, whatever shape Codex sent it in."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for entry in content:
            if isinstance(entry, str):
                parts.append(entry)
            elif isinstance(entry, dict):
                parts.append(str(entry.get("text") or ""))
        return "".join(part for part in parts if part)
    return ""


def _command_text(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(str(part) for part in command)
    return str(command or "")


def _plan_items(plan: Any) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for index, step in enumerate((plan or [])[:128]):
        if not isinstance(step, dict):
            continue
        status = str(step.get("status") or "pending")
        mapped = {"inProgress": "in_progress"}.get(status, status)
        if mapped not in {"pending", "in_progress", "completed"}:
            mapped = "pending"
        items.append({"id": str(index), "text": str(step.get("step") or ""), "status": mapped})
    return items


def _reason(holder: dict[str, Any]) -> str:
    """What Codex says went wrong, in the `error` of a notification or of a turn."""
    error = holder.get("error")
    return str(error.get("message") or "")[:MAX_ERROR_CHARS] if isinstance(error, dict) else ""


@dataclass(slots=True)
class Begun:
    """What has been told of an item that is under way."""

    started_at: int
    # The item as it stood last, unless it is not known or too long to keep.
    item: dict[str, Any] | None = None
    output: str = ""
    # How many characters of its text have gone out.
    said: int = 0


def _beyond(known: str, latest: str) -> str:
    """What a later look at an output has after the part that is known.

    A long output is given by its last characters alone, which may begin within the known part.
    """
    if latest.startswith(known):
        return latest[len(known) :]
    probe = known[-OUTPUT_PROBE:]
    found = latest.rfind(probe)
    return latest[found + len(probe) :] if found >= 0 else latest


class CodexTranslator:
    """Stateful per-thread mapping from Codex events to protocol events."""

    def __init__(self, cwd: str | None = None, *, mirror_user_messages: bool = True) -> None:
        """`mirror_user_messages` turns Codex's own echo of the prompt into a `user_message`.

        A rollout read from disk is the only record of what the user typed in a terminal, so it
        mirrors. The live app-server stream echoes prompts the daemon itself sent, which the
        adapter has already published with the right `block_id` and `source`, so it does not.
        """
        self.cwd = cwd
        self.turn_id: str | None = None
        self.usage: dict[str, Any] = {}
        self._mirror_user_messages = mirror_user_messages
        # A review runs as a turn of its own on this thread, and the brief the
        # reviewer is given arrives as a `userMessage` item. Nobody typed it, so
        # it is not a bubble (A27).
        self.reviewing = False
        # The failure last told and the turn it was of, which the end of that
        # turn carries once more.
        self.told: tuple[str, str] | None = None
        self._started_at: dict[str, int] = {}
        self._items: dict[str, dict[str, Any]] = {}
        self._output: dict[str, str] = {}
        # How many characters of a streamed item have gone out.
        self._said: dict[str, int] = {}

    def begun(self, item_id: str) -> Begun:
        """How far an item that is under way has been told, which the next client goes on from."""
        item = self._items.get(item_id)
        if item is not None and len(json.dumps(item)) > MAX_LEFT_CHARS:
            item = None
        return Begun(
            started_at=self._started_at.get(item_id) or now_ms(),
            item=item,
            output=self._output.get(item_id, ""),
            said=self._said.get(item_id, 0),
        )

    def go_on_with(self, item_id: str, begun: Begun) -> None:
        """Take an item up where the last client's translator left it (A86)."""
        self._started_at[item_id] = begun.started_at
        self._said[item_id] = begun.said
        if begun.item is not None:
            self._items[item_id] = begun.item
        if begun.output:
            self._output[item_id] = begun.output

    def pending_change(self, item_id: str) -> dict[str, Any]:
        """What a patch that was streamed gives its approval, a `title` and a `diff`, or nothing."""
        return change_fields(file_changes(self._items.get(item_id) or {}), self.cwd)

    # ------------------------------------------------------------ live feed

    def notification(self, method: str, params: dict[str, Any]) -> list[Emit]:
        data = normalise(params)
        if method == "item/agentMessage/delta":
            return self._delta("assistant_text", data)
        if method in {"item/reasoning/summaryTextDelta", "item/reasoning/textDelta"}:
            return self._delta("thinking", data)
        if method == "item/plan/delta":
            return []
        if method == "turn/plan/updated":
            return [Emit("todos", {"items": _plan_items(data.get("plan"))})]
        if method == "item/commandExecution/outputDelta":
            return self._output_delta(data)
        if method == "item/fileChange/patchUpdated":
            return self.item(dict(data, type="fileChange", id=data.get("itemId")), False)
        if method == "item/started":
            return self.item(data.get("item") or {}, False, data.get("startedAtMs"))
        if method == "item/completed":
            return self.item(data.get("item") or {}, True, data.get("completedAtMs"))
        if method == "turn/started":
            turn = data.get("turn") or {}
            self.turn_id = str(turn.get("id") or "") or None
            return []
        if method == "turn/completed":
            return self._turn_completed(data.get("turn") or {})
        if method == "thread/tokenUsage/updated":
            return self._token_usage(data.get("tokenUsage") or {})
        if method == "error":
            return self._failure(data)
        return []

    def _delta(self, kind: str, data: dict[str, Any]) -> list[Emit]:
        delta = str(data.get("delta") or "")
        item_id = str(data.get("itemId") or "")
        if not delta or not item_id:
            return []
        self._said[item_id] = self._said.get(item_id, 0) + len(delta)
        return [Emit(kind, {"block_id": item_id, "delta": delta}, delta=True)]

    def _output_delta(self, data: dict[str, Any]) -> list[Emit]:
        """`tool_call` has no delta form, so republish the block with more output."""
        item_id = str(data.get("itemId") or "")
        delta = str(data.get("delta") or "")
        if not item_id or not delta:
            return []
        buffered = (self._output.get(item_id, "") + delta)[-MAX_OUTPUT_CHARS:]
        self._output[item_id] = buffered
        item = self._items.get(item_id)
        if item is None:
            return []
        return [
            self._tool_emit(
                dict(item, aggregatedOutput=buffered),
                item_type(item),
                item_id,
                self._started_at.get(item_id, now_ms()),
                False,
                None,
            )
        ]

    def _failure(self, data: dict[str, Any]) -> list[Emit]:
        """An `error` notification, unless the server is trying again by itself.

        With `willRetry` nothing has failed: the turn is still running.
        """
        if data.get("willRetry"):
            return []
        reason = _reason(data) or "codex error"
        self.told = (str(data.get("turnId") or self.turn_id or ""), reason)
        return [Emit("error", {"message": reason})]

    def _turn_completed(self, turn: dict[str, Any]) -> list[Emit]:
        status = str(turn.get("status") or "completed")
        stop_reason = {
            "completed": "completed",
            "interrupted": "interrupted",
            "failed": "error",
        }.get(status, "completed")
        fields: dict[str, Any] = {
            "stop_reason": stop_reason,
            "duration_ms": int(turn.get("durationMs") or 0),
        }
        # Amendment A35: the turn names the usage limit but not the window,
        # which the caller fills in from `account/rateLimits/read`.
        limit = codex_turn_limit(turn)
        if limit is not None:
            fields["limit"] = limit
        if self.usage:
            fields["usage"] = dict(self.usage)
        self.turn_id = None
        emits = [Emit("turn_completed", fields)]
        failure = (str(turn.get("id") or ""), _reason(turn))
        if failure[1] and failure != self.told:
            self.told = failure
            emits.insert(0, Emit("error", {"message": failure[1]}))
        return emits

    def _token_usage(self, usage: dict[str, Any]) -> list[Emit]:
        total = usage.get("total") or {}
        window = usage.get("modelContextWindow")
        summary: dict[str, Any] = {
            "input_tokens": int(total.get("inputTokens") or 0),
            "output_tokens": int(total.get("outputTokens") or 0),
            "total_tokens": int(total.get("totalTokens") or 0),
        }
        if isinstance(window, int):
            summary["context_window"] = window
            if "total_tokens" in summary:
                summary["context_used"] = summary["total_tokens"]
        if summary:
            self.usage.update(summary)
        return []

    # ------------------------------------------------------------ item feed

    def again(self, raw: dict[str, Any]) -> list[Emit]:
        """An item that is under way, told of once more as if it began.

        Codex does that for a client that comes back to a thread, and gives the text or the output
        the item has come to. What of it has not gone out goes out now, as the deltas that were
        missed; nothing else in it is news.
        """
        item = normalise(raw)
        item_id, kind = str(item.get("id") or ""), item_type(item)
        if kind == "agentMessage":
            return self._unsaid(item_id, item)
        if kind in _TOOL_KIND_BY_ITEM:
            # One that was too long to be left is here again, whole.
            self._items.setdefault(item_id, item)
        if kind != "commandExecution":
            return []
        latest = str(item.get("aggregatedOutput") or "")
        missed = _beyond(self._output.get(item_id, ""), latest)
        return self._output_delta({"itemId": item_id, "delta": missed})

    def _unsaid(self, item_id: str, item: dict[str, Any]) -> list[Emit]:
        """What has not gone out of a message under way: nothing, unless it is met in the middle."""
        rest = str(item.get("text") or "")[self._said.get(item_id, 0) :]
        return self._delta("assistant_text", {"itemId": item_id, "delta": rest})

    def item(
        self, raw: dict[str, Any], completed: bool, timestamp: int | None = None
    ) -> list[Emit]:
        item = normalise(raw)
        kind = item_type(item)
        item_id = str(item.get("id") or "")
        if not item_id:
            return []
        # One that is met at its end says itself when it began.
        began = item.get("startedAtMs") or timestamp or now_ms()
        started_at = self._started_at.setdefault(item_id, int(began))
        if completed:
            self._said.pop(item_id, None)
        if kind in _TOOL_KIND_BY_ITEM:
            self._items[item_id] = item
            if completed:
                self._output.pop(item_id, None)
            elif item.get("aggregatedOutput"):
                # One that is met in the middle, whose output goes on behind this.
                self._output[item_id] = str(item["aggregatedOutput"])[-MAX_OUTPUT_CHARS:]
            elif self._output.get(item_id):
                item = dict(item, aggregatedOutput=self._output[item_id])

        if kind in _NOTICES:
            if kind == "enteredReviewMode":
                self.reviewing = True
            elif kind == "exitedReviewMode":
                self.reviewing = False
            # The item arrives twice, and a `notice` owns no block to replace,
            # so only the completion of it is published.
            return [Emit("notice", {"level": "info", "text": _NOTICES[kind]})] if completed else []

        if kind == "userMessage":
            if not self._mirror_user_messages or self.reviewing:
                return []
            text = text_of(item.get("content"))
            if not text:
                return []
            return [
                Emit(
                    "user_message",
                    {"block_id": item_id, "text": text, "source": "terminal"},
                )
            ]
        if kind == "agentMessage":
            if not completed:
                return self._unsaid(item_id, item)
            text = str(item.get("text") or "") or text_of(item.get("content"))
            if not text:
                return []
            return [Emit("assistant_text", {"block_id": item_id, "text": text, "done": True})]
        if kind == "reasoning":
            if not completed:
                return []
            summary = item.get("summary") or item.get("summaryText") or []
            text = text_of(summary) or text_of(item.get("content"))
            if not text:
                return []
            return [Emit("thinking", {"block_id": item_id, "text": text, "done": True})]
        if kind == "plan":
            return [Emit("todos", {"items": _plan_items(item.get("steps") or item.get("plan"))})]
        if kind in _TOOL_KIND_BY_ITEM:
            return [self._tool_emit(item, kind, item_id, started_at, completed, timestamp)]
        return []

    def _tool_emit(
        self,
        item: dict[str, Any],
        kind: str,
        item_id: str,
        started_at: int,
        completed: bool,
        timestamp: int | None,
    ) -> Emit:
        status = _STATUS_MAP.get(
            str(item.get("status") or ""), "running" if not completed else "succeeded"
        )
        fields: dict[str, Any] = {
            "block_id": item_id,
            "tool": self._tool_name(item, kind),
            "tool_kind": _TOOL_KIND_BY_ITEM.get(kind, "other"),
            "title": self._title(item, kind),
            "status": status,
            "started_at": started_at,
        }
        if kind == "commandExecution":
            fields.update(self._as_read(item))
            fields["input"] = {
                "command": _command_text(item.get("command")),
                "cwd": str(item.get("cwd") or ""),
            }
            output = item.get("aggregatedOutput")
            if isinstance(output, str) and output:
                fields["output"] = output[:MAX_OUTPUT_CHARS]
            exit_code = item.get("exitCode")
            if isinstance(exit_code, int):
                fields["summary"] = f"exit {exit_code}"
                if completed and exit_code != 0:
                    fields["status"] = "failed"
        elif kind == "fileChange":
            changes = file_changes(item)
            fields.update(change_fields(changes, self.cwd))
            if len(changes) > 1:
                fields["summary"] = f"{len(changes)} files"
        elif kind == "mcpToolCall":
            fields["input"] = {
                "server": str(item.get("server") or ""),
                "tool": str(item.get("tool") or ""),
                "arguments": item.get("arguments"),
            }
            result = item.get("result")
            if result is not None:
                fields["output"] = text_of(result) or str(result)[:MAX_OUTPUT_CHARS]
        elif kind == "webSearch":
            fields["input"] = {"query": str(item.get("query") or "")}
        if completed:
            ended_at = int(timestamp or now_ms())
            fields["ended_at"] = ended_at
            duration = item.get("durationMs")
            fields["duration_ms"] = (
                int(duration) if isinstance(duration, int) else max(0, ended_at - started_at)
            )
        return Emit("tool_call", fields)

    def _as_read(self, item: dict[str, Any]) -> dict[str, str]:
        """What makes a command that only reads files a reading, like that of any other agent."""
        paths = [within(path, self.cwd) for path in files_read(item)]
        return {"tool": "Read", "tool_kind": "read", "title": named(paths)} if paths else {}

    def _tool_name(self, item: dict[str, Any], kind: str) -> str:
        if kind == "mcpToolCall":
            return f"{item.get('server') or 'mcp'}.{item.get('tool') or 'tool'}"
        if kind == "commandExecution":
            return "Shell"
        if kind == "fileChange":
            return "Apply patch"
        return kind[:1].upper() + kind[1:]

    def _title(self, item: dict[str, Any], kind: str) -> str:
        if kind == "commandExecution":
            command = _command_text(item.get("command"))
            return command.splitlines()[0][:200] if command else "shell"
        if kind == "fileChange":
            return "apply patch"
        if kind == "webSearch":
            return str(item.get("query") or "web search")
        if kind == "mcpToolCall":
            return str(item.get("tool") or "mcp tool")
        if kind == "subAgentActivity":
            return str(item.get("agentPath") or "subagent")
        if kind == "imageView":
            return str(item.get("path") or "image")
        return kind
