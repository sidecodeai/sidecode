"""`python -m rc_client.channel.pty`: the terminal the device can type into (A40).

The shim starts an attachable Claude Code inside this proxy. It is a
pseudo-terminal and nothing else: bytes go from the real terminal to the CLI
and back byte for byte, the window size follows, signals are passed on, and the
exit status is the CLI's. The person notices it only by what it makes possible
— a phone changing the model, the effort or compacting the context, typed into
the terminal exactly as they would type it themselves.

Four rules shape the file. **The terminal never waits for the daemon**: the
socket is dialled with backoff on the same loop that relays bytes, and every
frame is best-effort, so a daemon that is restarting, gone or wedged costs the
person nothing. **Nothing heavy is imported**: this process runs before the CLI
does, so the module-level imports are stdlib only and the socket path — which
needs the device's configuration — is read after the CLI has already started.
**The CLI's terminal goes when the person's does**: once the window is closed
our end of the CLI's terminal closes too, so the kernel hangs the CLI up as it
would have without us. Left open with nobody reading it, that terminal keeps a
CLI on its way out for ever, waiting for its last output to be taken and deaf
to every signal. One that stays all the same is told to go, and then killed.
**When the CLI stops, the person gets their shell**: Claude Code asks for that
on Ctrl-Z, but in a session of its own, with no shell in it to continue it, the
kernel ignores the request, and the CLI would wait for ever for its `fg`. So a
CLI that lets go of its terminal after that key is stopped here, and this
process stops with its whole job, as the shell expects of the two.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import re
import select
import signal
import socket
import struct
import sys
import termios
import time
import tty
from pathlib import Path
from typing import Any

from . import versions, wire
from .screen import Keyboard, Screen

READ_BYTES = 64 * 1024
# The daemon may be down, restarting or not installed; none of that is the
# terminal's problem, so reconnection is silent. A daemon that restarts is back
# within seconds, and the terminal cannot be typed into until it has dialled
# back, so the wait stays short: a refused connection to a local socket costs
# nothing.
RECONNECT_FIRST = 0.5
RECONNECT_MAX = 2.0
SOCKET_TIMEOUT = 2.0
# Without the daemon there is nothing to wake up for, so the loop only needs a
# timeout fine enough to retry the connection on time.
IDLE_TIMEOUT = 0.5
EXEC_FAILED = 127
# A CLI whose terminal is gone may be saving its state or handing its work over,
# so it has this long to go by itself, then to go once it is told to, and last
# to be collected once it is killed. None of these waits is without a limit.
LEAVE_LIMIT = 10.0
TERM_LIMIT = 3.0
KILL_LIMIT = 3.0
# How often a CLI on its way out is looked at.
REAP_INTERVAL = 0.05
# How long a CLI has to let go of its terminal once it can read a Ctrl-Z, how
# often that is looked at, and how long it is then left to get as far as asking
# for its stop. Claude Code 2.1.354 lets go after a quarter of a second.
SUSPEND_LIMIT = 5.0
SUSPEND_INTERVAL = 0.05
SUSPEND_SETTLE = 0.1
# How long it has to take its terminal back once it goes on.
RESUME_LIMIT = 5.0
# How many reads the last output of a CLI gets once it has ended or stopped, far
# more than it takes. Another program may go on printing there for ever.
DRAIN_READS = 100

# Ctrl-Z as a terminal sends it: the control byte, or one of the two sequences
# for a CLI that has asked it to tell more keys apart. Which other keys were
# held is not looked at, since only what the CLI then does counts.
_CTRL_Z = re.compile(rb"\x1a|\x1b\[(?:(?:[\d:]*:)?122(?::[\d:]*)?;[\d:]+u|27;\d+;122~)")

_FORWARDED = frozenset({int(signal.SIGTERM), int(signal.SIGHUP), int(signal.SIGINT)})


class TerminalGone(Exception):
    """The person's terminal has closed, so the CLI's closes with it."""


def _noop(signum: int, frame: Any) -> None:
    """Installed so the signal reaches the loop through the wakeup pipe."""


def _write_all(fd: int, data: bytes) -> bool:
    """Write every byte, or report that the other end is gone."""
    view = memoryview(data)
    while view:
        try:
            written = os.write(fd, view)
        except InterruptedError:
            continue
        except BlockingIOError:
            select.select([], [fd], [], 0.05)
            continue
        except OSError:
            return False
        view = view[written:]
    return True


def _window_size(fd: int) -> bytes | None:
    try:
        return fcntl.ioctl(fd, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
    except OSError:
        return None


def _copy_window(source: int, target: int) -> None:
    size = _window_size(source)
    if size is None:
        return
    with contextlib.suppress(OSError):
        fcntl.ioctl(target, termios.TIOCSWINSZ, size)


def _set_modes(terminal: int, modes: list[Any]) -> None:
    """Give a terminal these modes once its output is out, whatever signals come in meanwhile."""
    while True:
        try:
            termios.tcsetattr(terminal, termios.TCSADRAIN, modes)
            return
        except termios.error as exc:
            if exc.args[0] != errno.EINTR:
                raise


def _stops_on_ctrl_z(terminal: int) -> bool:
    """Whether Ctrl-Z on this terminal is a signal, rather than a key for its program to read."""
    try:
        return bool(termios.tcgetattr(terminal)[3] & termios.ISIG)
    except (termios.error, OSError):
        return False


def _exit_status(status: int) -> int:
    """What `waitpid` said, as the status a shell would give for it."""
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return os.WEXITSTATUS(status)


class DaemonLink:
    """The daemon end of the proxy: one frame per line, never blocking for long."""

    def __init__(self, pid: int, tool_batch: bool = False) -> None:
        self._pid = pid
        self._tool_batch = tool_batch
        self._socket: socket.socket | None = None
        self._buffer = b""
        self._next_attempt = 0.0
        self._backoff = RECONNECT_FIRST

    @property
    def fileno(self) -> int | None:
        return self._socket.fileno() if self._socket is not None else None

    def due_in(self) -> float:
        """Seconds until the next dial; the loop uses it as its select timeout."""
        if self._socket is not None:
            return IDLE_TIMEOUT
        return max(0.0, self._next_attempt - time.monotonic())

    def dial(self) -> None:
        """Try once, if it is time, and say who we are when it works."""
        if self._socket is not None or time.monotonic() < self._next_attempt:
            return
        self._next_attempt = time.monotonic() + self._backoff
        self._backoff = min(RECONNECT_MAX, self._backoff * 2)
        path = _socket_path()
        if path is None:
            return
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(SOCKET_TIMEOUT)
            sock.connect(path)
        except OSError:
            return
        self._socket = sock
        self._buffer = b""
        if self.send(wire.pty_register(self._pid, self._tool_batch)):
            self._backoff = RECONNECT_FIRST

    def send(self, frame: dict[str, Any]) -> bool:
        sock = self._socket
        if sock is None:
            return False
        try:
            sock.sendall(wire.encode(frame))
        except OSError:
            self.close()
            return False
        return True

    def receive(self) -> list[dict[str, Any]]:
        """Whatever whole frames have arrived; an empty read closes the link."""
        sock = self._socket
        if sock is None:
            return []
        try:
            chunk = sock.recv(READ_BYTES)
        except (TimeoutError, BlockingIOError):
            return []
        except OSError:
            chunk = b""
        if not chunk:
            self.close()
            return []
        self._buffer += chunk
        if len(self._buffer) > wire.MAX_LINE_BYTES:
            self.close()
            return []
        frames: list[dict[str, Any]] = []
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            message = wire.decode(line)
            if message is not None:
                frames.append(message)
        return frames

    def close(self) -> None:
        sock, self._socket = self._socket, None
        self._buffer = b""
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.close()


def _socket_path() -> str | None:
    """Where the daemon listens, read late so the terminal starts at once.

    `rc_client.channel.paths` reads the device's configuration, which costs
    more to import than everything else in this process put together.
    """
    try:
        from .paths import socket_path

        return str(socket_path())
    except Exception:
        return None


class PtyProxy:
    """One CLI in a pseudo-terminal, relayed to the real one."""

    def __init__(self, command: list[str], tool_batch: bool = False) -> None:
        self.command = command
        self.tool_batch = tool_batch
        self.child = 0
        self.master = -1
        self.screen = Screen()
        self.keyboard = Keyboard()
        self._stdin = sys.stdin.fileno()
        self._stdout = sys.stdout.fileno()
        self._stdin_is_terminal = os.isatty(self._stdin)
        self._saved: list[Any] | None = None
        self._wake_read = -1
        self._wake_write = -1
        self._reading_stdin = True
        # What was typed and the CLI's terminal had no room for yet. It needs no
        # limit: only a person at a terminal and their device add to it.
        self._untaken = bytearray()
        # Until when a Ctrl-Z may make the CLI let go of its terminal, since when it has, and until
        # when it may take it back once it goes on.
        self._ctrl_z_until = 0.0
        self._let_go_at = 0.0
        self._resuming_until = 0.0
        # What the kernel says of the CLI, once each: that it has stopped, and how it ended.
        self._stopped = False
        self._status: int | None = None

    # ----------------------------------------------------------------- setup

    def spawn(self) -> None:
        """Start the CLI on a terminal of its own, sized like the real one."""
        master, slave = os.openpty()
        self._copy_terminal(slave)
        _copy_window(self._stdin, master)
        pid = os.fork()
        if pid == 0:
            self._become_child(master, slave)
        os.close(slave)
        os.set_blocking(master, False)
        self.master = master
        self.child = pid

    def _copy_terminal(self, slave: int) -> None:
        """Give the CLI the same line discipline the person's terminal has."""
        with contextlib.suppress(termios.error, OSError):
            termios.tcsetattr(slave, termios.TCSANOW, termios.tcgetattr(self._stdin))

    def _become_child(self, master: int, slave: int) -> None:
        """Never returns: this is the forked process, on its way to the CLI."""
        try:
            os.close(master)
            os.setsid()
            with contextlib.suppress(OSError):
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
            for target in (0, 1, 2):
                os.dup2(slave, target)
            if slave > 2:
                os.close(slave)
            os.execvp(self.command[0], self.command)
        except BaseException:
            os._exit(EXEC_FAILED)
        os._exit(EXEC_FAILED)

    def raw_mode(self) -> None:
        try:
            self._saved = termios.tcgetattr(self._stdin)
            tty.setraw(self._stdin)
        except (termios.error, OSError):
            self._saved = None

    def restore(self) -> None:
        if self._saved is None:
            return
        with contextlib.suppress(termios.error, OSError):
            _set_modes(self._stdin, self._saved)
        self._saved = None

    def catch_signals(self) -> None:
        """Route signals through a pipe, so the relay loop sees them at once."""
        self._wake_read, self._wake_write = os.pipe()
        for fd in (self._wake_read, self._wake_write):
            os.set_blocking(fd, False)
        for number in (int(signal.SIGWINCH), int(signal.SIGCHLD), *_FORWARDED):
            with contextlib.suppress(OSError, ValueError):
                signal.signal(number, _noop)
        with contextlib.suppress(OSError, ValueError):
            signal.set_wakeup_fd(self._wake_write)

    # ------------------------------------------------------------------ loop

    def run(self) -> int:
        """Relay until one end is gone, then see the CLI off and return its exit status."""
        try:
            with contextlib.closing(DaemonLink(self.child, self.tool_batch)) as link:
                self._relay(link)
            return self._reap()
        except TerminalGone:
            return self._hang_up()

    def _relay(self, link: DaemonLink) -> None:
        """Carry bytes both ways until the CLI has left its terminal, or raise `TerminalGone`."""
        while True:
            link.dial()
            link_fd = link.fileno
            sinks = [self.master] if self._untaken and not self._is_away() else []
            wait = link.due_in()
            if self._ctrl_z_until or self._resuming_until:
                wait = min(wait, SUSPEND_INTERVAL)
            try:
                ready, room, _ = select.select(self._sources(link_fd), sinks, [], wait)
            except InterruptedError:
                continue
            except OSError as exc:
                raise TerminalGone from exc
            if self._wake_read in ready:
                self._signals()
            if room:
                self._type(b"")
            if self._stdin in ready and not self._from_keyboard():
                self._reading_stdin = False
            if link_fd is not None and link_fd in ready:
                for message in link.receive():
                    self._answer(link, message)
            if self.master in ready and not self._from_child():
                return
            if not self._follow_child(link):
                return

    def _follow_child(self, link: DaemonLink) -> bool:
        """Go along with what has become of the CLI, or report that it has ended."""
        self._look_at_child()
        if self._status is not None:
            self._drain()
            return False
        if self._stopped or self._has_let_go():
            self._suspend(link)
        elif self._resuming_until:
            self._continue_again()
        return True

    def _sources(self, link_fd: int | None) -> list[int]:
        """Everything the relay listens to at the moment.

        What is typed while the CLI is stopping is left for the shell.
        """
        sources = [self.master, self._wake_read]
        if self._reading_stdin and not self._let_go_at:
            sources.append(self._stdin)
        if link_fd is not None:
            sources.append(link_fd)
        return sources

    def _signals(self) -> list[int]:
        """Act on the signals that have come in, and return those that were passed on to the CLI."""
        try:
            numbers = os.read(self._wake_read, 512)
        except OSError:
            return []
        for number in numbers:
            if number in _FORWARDED:
                self._signal_child(number)
            elif number == signal.SIGWINCH and self.master >= 0:
                _copy_window(self._stdin, self.master)
        return [number for number in numbers if number in _FORWARDED]

    def _signal_child(self, number: int) -> None:
        """Signal the CLI, unless it has ended and its pid may be another's.

        It is continued with its whole group, as a shell does it: a launcher may stand between this
        process and the CLI that waits for that.
        """
        if self._status is not None:
            return
        with contextlib.suppress(OSError):
            if number == signal.SIGCONT:
                os.killpg(self.child, number)
            else:
                os.kill(self.child, number)

    def _look_at_child(self) -> None:
        """Take note of what the kernel has to say of the CLI, which it says only once."""
        if self._status is not None:
            return
        try:
            pid, status = os.waitpid(self.child, os.WNOHANG | os.WUNTRACED)
        except OSError:
            self._status = 0
            return
        if pid and os.WIFSTOPPED(status):
            self._stopped = True
        elif pid:
            self._status = _exit_status(status)

    def _from_keyboard(self) -> bool:
        """The person typed: it goes to the CLI untouched, and is counted.

        A terminal in raw mode has no key for end-of-file, so one that reads as
        that, or not at all, has closed.
        """
        try:
            data = os.read(self._stdin, READ_BYTES)
        except BlockingIOError:
            # Another program left the terminal non-blocking, and there was nothing.
            return True
        except OSError:
            data = b""
        if not data:
            if self._stdin_is_terminal:
                raise TerminalGone
            return False
        self.keyboard.feed(data)
        if _CTRL_Z.search(data):
            self._ctrl_z_until = time.monotonic() + SUSPEND_LIMIT
            self._resuming_until = 0.0
        return self._type(data)

    def _type(self, data: bytes) -> bool:
        """Give the CLI what was typed, or report that it is going.

        What its terminal has no room for is kept, in order, until there is
        some. Waiting for that here would leave the CLI's output unread, and a
        CLI that prints before it reads would wait for that in turn, for ever.
        It would also hide the end of the person's terminal, so the keyboard is
        read on however much is kept.

        What comes while the CLI is away from its terminal is kept as well: that
        terminal is in line mode then, and throws away what is more than a line.
        """
        self._untaken += data
        while self._untaken and not self._is_away():
            try:
                taken = os.write(self.master, self._untaken)
            except BlockingIOError:
                return True
            except OSError:
                self._untaken.clear()
                return False
            del self._untaken[:taken]
        return True

    def _from_child(self) -> bool:
        """The CLI printed: it goes to the real terminal, and is remembered."""
        try:
            data = os.read(self.master, READ_BYTES)
        except BlockingIOError:
            return True
        except OSError:
            # A pseudo-terminal whose last slave closed reads as EIO, not EOF.
            return False
        if not data:
            return False
        self.screen.feed(data)
        if not _write_all(self._stdout, data):
            raise TerminalGone
        return True

    def _drain(self) -> None:
        """Relay what is left of what the CLI has printed."""
        for _ in range(DRAIN_READS):
            if not select.select([self.master], [], [], 0)[0] or not self._from_child():
                return

    def _answer(self, link: DaemonLink, message: dict[str, Any]) -> None:
        """One request from the daemon, answered under the id it came with."""
        request_id = str(message.get("id") or "")
        kind = message.get("type")
        if not request_id:
            return
        draft, idle_for = self.keyboard.draft, self.keyboard.idle_for
        if kind == wire.KEYS:
            data = str(message.get("data") or "").encode("utf-8")
            shown = message.get("if_ends_with")
            if isinstance(shown, str) and (self._untaken or not self.screen.ends_with(shown)):
                # A63: the screen moved since the daemon read it, or may yet when
                # the CLI takes what was typed before, so the key could land on
                # something else; it is not typed.
                link.send(wire.typed(request_id, draft, idle_for, sent=False))
                return
            if message.get("clear"):
                self.screen.reset()
            if data:
                self._type(data)
            link.send(wire.typed(request_id, draft, idle_for))
        elif kind == wire.SCREEN:
            link.send(wire.screen(request_id, self.screen.text(), draft, idle_for))
        elif kind == wire.STATE:
            link.send(wire.state(request_id, draft, idle_for))

    # ---------------------------------------------------------------- Ctrl-Z

    def _is_away(self) -> bool:
        """Whether the CLI has let go of its terminal over a Ctrl-Z, and has yet to take it back."""
        return bool(self._ctrl_z_until or self._resuming_until) and _stops_on_ctrl_z(self.master)

    def _has_let_go(self) -> bool:
        """Whether a Ctrl-Z has made the CLI let go of its terminal, for long enough to mean it.

        A CLI that takes it for a key like any other keeps its terminal, and nothing comes of it.
        """
        if not self._ctrl_z_until:
            return False
        now = time.monotonic()
        if self._untaken:
            # The key may be among it, so the CLI has yet to see it.
            self._ctrl_z_until = now + SUSPEND_LIMIT
        if self._is_away():
            self._let_go_at = self._let_go_at or now
            return now - self._let_go_at >= SUSPEND_SETTLE
        self._let_go_at = 0.0
        if now >= self._ctrl_z_until:
            self._ctrl_z_until = 0.0
        return False

    def _suspend(self, link: DaemonLink) -> None:
        """Stop with the CLI, and go on with it once the shell continues this job.

        The whole job stops, as the CLI would have it without us: `claude` may have been started by
        a script. Where no shell looks after the job, the kernel ignores that, and the CLI goes on
        at once. The daemon gets no answer meanwhile and gives up on what it asked. That goes with
        the connection, so that no key is typed long after it was meant, but for one the proxy had
        taken already as the CLI let go of its terminal: that is typed after `fg`.
        """
        # Not its helpers: one that is stopped would not notice if the CLI were killed now, and the
        # bridge would stand for a session that is gone.
        self._signal_child(signal.SIGSTOP)
        self._drain()
        # A second Ctrl-Z that is still waiting wanted what has now happened.
        self._untaken = bytearray(_CTRL_Z.sub(b"", self._untaken))
        self._ctrl_z_until = self._let_go_at = 0.0
        modes = self._saved
        self.restore()
        os.kill(0, signal.SIGTSTP)
        self._take_terminal(modes)
        _copy_window(self._stdin, self.master)
        link.close()
        # Whoever continued it was at the keyboard, and the CLI has its terminal to set up first.
        self.keyboard.last_key_at = time.monotonic()
        # The kernel may still have this stop to tell, which would pass for a new one later on.
        self._look_at_child()
        self._stopped = False
        self._resuming_until = time.monotonic() + RESUME_LIMIT
        self._signal_child(signal.SIGCONT)

    def _continue_again(self) -> None:
        """Continue a CLI that has yet to take its terminal back.

        On a busy machine it may have been stopped a moment before it was ready to hear of that.
        """
        if self._is_away() and time.monotonic() < self._resuming_until:
            self._signal_child(signal.SIGCONT)
        else:
            self._resuming_until = 0.0

    def _take_terminal(self, modes: list[Any] | None) -> None:
        """Put the person's terminal back into raw mode, which had `modes` when the job stopped.

        In the background (`bg`) the kernel stops the job again for trying, until `fg`. A job that
        is told to end there must not wait for that: its terminal is as good as gone.
        """
        while modes is not None:
            told, in_front = self._signals(), self._in_front()
            if told and not in_front:
                raise TerminalGone
            try:
                found = termios.tcgetattr(self._stdin)
                tty.setraw(self._stdin, termios.TCSADRAIN)
            except termios.error as exc:
                if exc.args[0] == errno.EINTR:
                    continue
                raise TerminalGone from exc
            # In the background they were those of the shell's own line editor.
            self._saved = found if in_front else modes
            return

    def _in_front(self) -> bool:
        """Whether the person's terminal is this job's at the moment, and not the shell's."""
        try:
            return os.tcgetpgrp(self._stdin) == os.getpgrp()
        except OSError:
            return False

    # ------------------------------------------------------------------- end

    def _reap(self) -> int:
        """The CLI's own exit status, which is this process's too, once it has ended.

        One that has closed its terminal may live on. The person's is theirs again meanwhile, so
        their Ctrl-C is a signal and reaches the CLI, and a hangup says that the window has closed.
        """
        self.restore()
        while True:
            self._look_at_child()
            if self._status is not None:
                return self._status
            select.select([self._wake_read], [], [], IDLE_TIMEOUT)
            if signal.SIGHUP in self._signals():
                raise TerminalGone

    def _hang_up(self) -> int:
        """Close the CLI's terminal, and return its exit status once it has gone.

        Closing it is what hangs the CLI up, and what was typed and not taken is
        dropped. A stopped CLI has to be woken to hear of it, which Linux does by
        itself and macOS does not. The modes of the person's terminal are left
        alone: it is dead.
        """
        self._saved = None
        with contextlib.suppress(OSError):
            os.close(self.master)
        self.master = -1
        for number, limit in (
            (signal.SIGCONT, LEAVE_LIMIT),
            (signal.SIGTERM, TERM_LIMIT),
            (signal.SIGKILL, KILL_LIMIT),
        ):
            self._signal_child(number)
            status = self._reap_within(limit)
            if status is not None:
                return status
        return 128 + signal.SIGKILL

    def _reap_within(self, limit: float) -> int | None:
        """The CLI's exit status, or None when it is still there after `limit` seconds.

        What this process is sent meanwhile is still passed on to it.
        """
        deadline = time.monotonic() + limit
        while True:
            self._look_at_child()
            if self._status is not None:
                return self._status
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            if select.select([self._wake_read], [], [], min(left, REAP_INTERVAL))[0]:
                self._signals()

    def close(self) -> None:
        self.restore()
        with contextlib.suppress(OSError, ValueError):
            signal.set_wakeup_fd(-1)
        for fd in (self.master, self._wake_read, self._wake_write):
            if fd >= 0:
                with contextlib.suppress(OSError):
                    os.close(fd)


def _command(argv: list[str]) -> list[str]:
    """Everything after `--` is the CLI to run."""
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv


def _shim_settings(argv: list[str]) -> str | None:
    """The shim's own settings file, which it names before `--` (A51)."""
    options = argv[: argv.index("--")] if "--" in argv else []
    if "--shim-settings" not in options:
        return None
    at = options.index("--shim-settings")
    return options[at + 1] if at + 1 < len(options) else None


def settings_for(command: list[str], shim_settings: str | None) -> tuple[list[str], bool]:
    """The command with the shim's settings file this CLI can load, and whether
    that file carries the `PostToolBatch` hook (A51).

    Only the shim's own file is touched, the last `--settings` it appended,
    known by its whole path: a file of the person's own is never swapped,
    whatever its name. A CLI too old for the hook, or one whose version cannot
    be read, gets the file without it, or no hooks at all when that is missing.
    """
    if shim_settings is None or "--settings" not in command:
        return command, False
    at = len(command) - 1 - command[::-1].index("--settings")
    if at + 1 >= len(command) or command[at + 1] != shim_settings:
        return command, False
    settings = Path(shim_settings)
    remembered = settings.with_name(versions.VERSIONS_NAME)
    if versions.runs_tool_batch_hooks(versions.binary_version(command[0], remembered)):
        return command, True
    lean = settings.with_name(versions.NO_BATCH_SETTINGS_NAME)
    if lean.is_file():
        return [*command[: at + 1], str(lean), *command[at + 2 :]], False
    return [*command[:at], *command[at + 2 :]], False


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    command = _command(arguments)
    if not command:
        print("rc-client pty: nothing to run", file=sys.stderr, flush=True)
        return 2
    command, tool_batch = settings_for(command, _shim_settings(arguments))
    proxy = PtyProxy(command, tool_batch)
    proxy.spawn()
    proxy.raw_mode()
    proxy.catch_signals()
    try:
        return proxy.run()
    finally:
        proxy.close()


if __name__ == "__main__":
    sys.exit(main())
