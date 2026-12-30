"""Amendment A40: the pseudo-terminal the shim starts Claude Code inside."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import fcntl
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
import tty
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from rc_client.channel import paths, wire
from rc_client.channel.pty import (
    RECONNECT_FIRST,
    RECONNECT_MAX,
    SUSPEND_LIMIT,
    SUSPEND_SETTLE,
    PtyProxy,
)
from rc_client.channel.pty import DaemonLink as ProxyLink
from rc_client.channel.screen import Keyboard, Screen
from rc_client.sessions.attach import AttachServer
from rc_client.sessions.ptys import PtyLink, TerminalSilent
from rc_client.sessions.typist import HIGHLIGHT

from .test_attach_channel import RecordingSink, short_dir  # noqa: F401  (fixture)

# A stand-in for the CLI: it reports its window size whenever the size
# changes, draws two picker rows in colour, and exits with a status of its own
# once a line is typed into it.
CHILD = r"""
import os, signal, sys

def show(*_):
    size = os.get_terminal_size()
    sys.stdout.write("size %dx%d\r\n" % (size.columns, size.lines))
    sys.stdout.flush()

signal.signal(signal.SIGWINCH, show)
show()
sys.stdout.write("\x1b]0;title\x07\x1b[2J\x1b[1;1H\x1b[32m  1. Default\x1b[0m\r\n")
sys.stdout.write("\u276f 2. Opus\r\n")
sys.stdout.flush()
line = sys.stdin.readline()
sys.stdout.write("typed %s\r\n" % line.strip())
sys.stdout.flush()
raise SystemExit(3)
"""


def test_the_screen_keeps_the_text_and_drops_the_escapes() -> None:
    screen = Screen()
    screen.feed(f"\x1b[2J\x1b[1;1H\x1b[32mhello\x1b[0m\r\n{HIGHLIGHT} 2. Opus\r\n".encode())
    screen.feed(f"{HIGHLIGHT} 3. Fable\r\n".encode())
    text = screen.text()
    assert "hello" in text
    assert f"{HIGHLIGHT} 3. Fable" in text
    assert "\x1b" not in text and "[32m" not in text


def test_an_osc_title_and_a_split_sequence_never_reach_the_text() -> None:
    screen = Screen()
    screen.feed(b"\x1b]0;a window title\x07ready")
    # One escape sequence, delivered in three reads.
    screen.feed(b"\x1b")
    screen.feed(b"[1;31")
    screen.feed(b"mred")
    assert screen.text().replace("\n", "") == "readyred"


def test_the_screen_keeps_only_its_tail() -> None:
    screen = Screen(limit=64)
    screen.feed(b"x" * 500)
    assert len(screen.text()) == 64


def test_the_keyboard_counts_a_draft_and_forgets_it_on_enter() -> None:
    keys = Keyboard()
    assert keys.draft == 0
    keys.feed(b"hello")
    assert keys.draft == 5
    keys.feed(b"\x7f")
    assert keys.draft == 4
    keys.feed(b"\r")
    assert keys.draft == 0
    keys.feed(b"again")
    keys.feed(b"\x15")
    assert keys.draft == 0
    keys.feed(b"more\x1b")
    assert keys.draft == 0
    assert keys.idle_for < 1.0


def test_one_backspace_takes_back_one_character_however_many_bytes_it_has() -> None:
    keys = Keyboard()
    keys.feed("改强度".encode())
    assert keys.draft == 3
    keys.feed(b"\x7f" * 3)
    assert keys.draft == 0


@pytest.mark.parametrize(
    "key",
    [
        b"\x1b[27u",
        b"\x1b[99;5u",
        b"\x1b[117;5u",
        b"\x1b[13u",
        b"\x1b[27;5;99~",
        b"\x1b[27;5;117~",
        b"\x1b[99;5:1u",
        b"\x1b[99;69u",
    ],
    ids=[
        "esc",
        "ctrl-c",
        "ctrl-u",
        "enter",
        "ctrl-c-old",
        "ctrl-u-old",
        "ctrl-c-event",
        "ctrl-c-caps",
    ],
)
def test_a_key_told_as_a_sequence_ends_the_draft_as_its_byte_does(key: bytes) -> None:
    keys = Keyboard()
    keys.feed(b"draft")
    keys.feed(key)
    assert keys.draft == 0


def test_keys_told_as_sequences_count_like_the_ones_they_are() -> None:
    keys = Keyboard()
    keys.feed(b"ab\x1b[127u")
    assert keys.draft == 1
    # Shift+Enter starts a line in the same draft; the arrows and a key let go are nothing.
    keys.feed(b"\x1b[13;2u")
    assert keys.draft == 2
    keys.feed(b"\x1b[A\x1b[57419u\x1b[1;5C\x1b[99;5:3u\x1b[57441;2u")
    assert keys.draft == 2


class Terminal:
    """A terminal for the proxy to live in, read in a thread so nothing blocks.

    The reader is told to stop before the master closes: a descriptor another
    thread is reading outlives its own close, and with it the terminal.
    """

    def __init__(self, columns: int = 100, lines: int = 24) -> None:
        self.primary, self.secondary = pty.openpty()
        os.set_blocking(self.primary, False)
        self._stopped, self._stop = os.pipe()
        self.resize(columns, lines)
        self.text = ""
        self._reader = threading.Thread(target=self._run, daemon=True)
        self._reader.start()

    def resize(self, columns: int, lines: int) -> None:
        fcntl.ioctl(self.secondary, termios.TIOCSWINSZ, struct.pack("HHHH", lines, columns, 0, 0))

    def type(self, data: bytes) -> None:
        """What the person at the keyboard sends."""
        os.write(self.primary, data)

    def paste(self, data: bytes, timeout: float = 20.0) -> bool:
        """More than a terminal holds, so it goes in as there is room; whether all of it did."""
        deadline = time.monotonic() + timeout
        left = memoryview(data)
        while left and time.monotonic() < deadline:
            if select.select([], [self.primary], [], 0.05)[1]:
                left = left[os.write(self.primary, left) :]
        return not left

    def _run(self) -> None:
        while True:
            ready, _, _ = select.select([self.primary, self._stopped], [], [])
            if self._stopped in ready:
                return
            try:
                chunk = os.read(self.primary, 65536)
            except BlockingIOError:
                continue
            except OSError:
                return
            if not chunk:
                return
            self.text += chunk.decode("utf-8", "replace")

    def in_line_mode(self) -> bool:
        """Whether the person's keys are read a line at a time, and make signals, as in a shell."""
        lflag: int = termios.tcgetattr(self.secondary)[3]
        return bool(lflag & termios.ICANON and lflag & termios.ISIG)

    async def until(self, needle: str, timeout: float = 5.0) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if needle in self.text:
                return
            await asyncio.sleep(0.05)
        raise AssertionError(f"{needle!r} never reached the terminal: {self.text!r}")

    def hang_up(self) -> None:
        """What closing the window does: the end its program holds goes, whoever has the other."""
        if self.primary < 0:
            return
        os.close(self._stop)
        self._reader.join(timeout=5)
        os.close(self.primary)
        self.primary = -1

    def close(self) -> None:
        self.hang_up()
        os.close(self.secondary)
        os.close(self._stopped)


@pytest.fixture
def terminal() -> Iterator[Terminal]:
    built = Terminal()
    try:
        yield built
    finally:
        built.close()


def _socket_in(home: Path) -> Path:
    """Where the proxy will dial, given `RC_CLIENT_HOME`."""
    return home / "state" / paths.SOCKET_NAME


# What a Python interpreter is told to run for the proxy.
THE_PROXY = ("-m", paths.pty_module())


def _spawn(
    terminal: Terminal,
    home: Path,
    script: str,
    *,
    proxy: Sequence[str] = THE_PROXY,
    stdin: int | None = None,
    leads_session: bool = False,
    keeps: Sequence[int] = (),
) -> subprocess.Popen[bytes]:
    """The proxy, running one throwaway script as if it were the CLI.

    Its process group is never this one: the proxy stops its whole job along with its CLI, and that
    would be the test run.
    """
    return subprocess.Popen(
        [sys.executable, *proxy, "--", sys.executable, "-c", script],
        stdin=terminal.secondary if stdin is None else stdin,
        stdout=terminal.secondary,
        stderr=terminal.secondary,
        start_new_session=leads_session,
        process_group=None if leads_session else 0,
        pass_fds=keeps,
        env={**os.environ, "RC_CLIENT_HOME": str(home)},
    )


async def _stop(proxy: subprocess.Popen[bytes], server: AttachServer) -> None:
    if proxy.poll() is None:
        proxy.kill()
    await asyncio.to_thread(proxy.wait, 5)
    await server.stop()


async def _until(ready: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if ready():
            return
        await asyncio.sleep(0.05)


async def _link_for(server: AttachServer, timeout: float = 20.0) -> PtyLink:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        pids = server.ptys.pids()
        if pids:
            link = server.ptys.get(pids[0])
            assert link is not None
            return link
        await asyncio.sleep(0.05)
    raise AssertionError("the pseudo-terminal proxy never registered")


async def test_the_proxy_relays_a_real_terminal_and_answers_the_daemon(
    short_dir: Path,  # noqa: F811
    terminal: Terminal,
) -> None:
    """One run of the proxy, end to end: registration, keys, screen, exit status."""
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    proxy = _spawn(terminal, short_dir, CHILD)
    try:
        link = await _link_for(server)
        # The CLI runs in the proxy, not as the proxy: a pid of its own.
        assert link.pid != proxy.pid

        # The window size was copied before the CLI could ask for it.
        await terminal.until("size 100x24")

        state = await link.screen()
        assert "1. Default" in state.text
        assert f"{HIGHLIGHT} 2. Opus" in state.text
        assert "\x1b" not in state.text
        assert "a window title" not in state.text
        assert state.draft == 0

        # The person types, and the count follows without the text leaving.
        terminal.type(b"ab")
        await asyncio.sleep(0.3)
        assert (await link.state()).draft == 2
        terminal.type(b"\x15")
        await asyncio.sleep(0.3)
        assert (await link.state()).draft == 0

        # A resize reaches the CLI as its own SIGWINCH.
        terminal.resize(120, 30)
        proxy.send_signal(signal.SIGWINCH)
        await terminal.until("size 120x30")

        # A63: keys on the condition that the screen still ends as it was read are held back
        # once something else is drawn, and go while nothing is.
        withheld = await link.keys_if_shown("never\r", "a menu that is not on screen")
        assert withheld.sent is False
        shown = (await link.screen()).text

        # And the device types, which ends the child.
        typed = await link.keys_if_shown("done\r", shown[-40:])
        assert typed.draft == 0 and typed.sent
        await terminal.until("typed done")
        assert "never" not in terminal.text
        assert await asyncio.to_thread(proxy.wait, 10) == 3
    finally:
        await _stop(proxy, server)


async def test_a_terminal_that_goes_away_is_forgotten(
    short_dir: Path,  # noqa: F811
    terminal: Terminal,
) -> None:
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    proxy = _spawn(terminal, short_dir, "import sys; sys.stdin.readline()")
    try:
        link = await _link_for(server)
        await link.keys("\r")
        assert await asyncio.to_thread(proxy.wait, 10) == 0
        await _until(lambda: not server.ptys.pids())
        assert server.ptys.pids() == []
        assert server.ptys.get(link.pid) is None
    finally:
        await _stop(proxy, server)


async def test_the_daemon_stops_while_a_terminal_is_still_attached(
    short_dir: Path,  # noqa: F811
    terminal: Terminal,
) -> None:
    """Shutting down must not wait for a terminal somebody is still using."""
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    proxy = _spawn(terminal, short_dir, "import sys; sys.stdin.readline()")
    try:
        await _link_for(server)
        await asyncio.wait_for(server.stop(), timeout=5)
        assert server.ptys.pids() == []
    finally:
        if proxy.poll() is None:
            proxy.kill()
        await asyncio.to_thread(proxy.wait, 5)


def test_the_registration_frame_names_the_cli_and_the_settings_it_was_given() -> None:
    assert wire.pty_register(1234) == {"type": "pty", "pid": 1234, "tool_batch": False}
    assert wire.pty_register(1234, True)["tool_batch"] is True
    assert wire.keys("r1", "\x1b[A") == {"type": "keys", "id": "r1", "data": "\x1b[A"}
    assert wire.keys("r1", "/model\r", clear=True)["clear"] is True
    assert wire.typed("r1", 3, 1.23456) == {
        "type": "typed",
        "id": "r1",
        "draft": 3,
        "idle_for": 1.235,
    }
    assert wire.screen_request("r2") == {"type": "screen", "id": "r2"}
    assert wire.state_request("r3") == {"type": "state", "id": "r3"}
    # A63: the condition goes only when there is one, and a reply says `sent` only to say no.
    assert wire.keys("r1", "\x1b", if_ends_with="Esc to cancel")["if_ends_with"] == "Esc to cancel"
    assert wire.typed("r1", 0, 0.0, sent=False)["sent"] is False


def test_the_screen_says_whether_it_still_ends_as_it_was_read() -> None:
    """A redraw appends, so a screen that ends the same way is the screen the daemon read."""
    screen = Screen()
    screen.feed(
        b"What do you want to do?\r\x1b[1B Enter to confirm \xc2\xb7 Esc to cancel\x1b[40;1H"
    )
    read = screen.text()
    assert screen.ends_with(read[-20:])
    assert screen.ends_with("")
    screen.feed(b"\r\x1b[1B? for shortcuts")
    assert not screen.ends_with(read[-20:])


def test_a_proxy_asks_a_restarting_daemon_again_within_two_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The terminal cannot be typed into until the proxy has dialled back, and a daemon that
    restarts is back within seconds: half a minute between tries left it unreachable long after."""
    monkeypatch.setattr("rc_client.channel.pty._socket_path", lambda: None)
    link = ProxyLink(4242)
    waits: list[float] = []

    for _ in range(10):
        link._next_attempt = 0.0
        link.dial()
        waits.append(link.due_in())

    assert RECONNECT_MAX == 2.0
    assert RECONNECT_FIRST - 0.05 <= waits[0] <= 1.0
    assert all(wait <= RECONNECT_MAX for wait in waits)
    assert waits[-1] > RECONNECT_MAX - 0.1, "and it settles at two seconds, not below"


# What every fake CLI below starts with. Its terminal is raw, as Claude Code's is. It gives its pid
# and the proxy's once it is ready to lose that terminal, and has an end of its own should a test
# never get to it.
FAKE = r"""
import contextlib, os, pathlib, select, signal, termios, time, tty

signal.alarm(60)
tty.setraw(0)

def ready():
    os.write(1, b"pid %d in %d ready\r\n" % (os.getpid(), os.getppid()))
"""

# Prints without pause until it is hung up on, then leaves as Claude Code does: the terminal gets
# its modes back once the last output has been taken.
CHATTY = (
    FAKE
    + r"""
told = []
signal.signal(signal.SIGHUP, lambda *_: told.append(True))
modes = termios.tcgetattr(1)
ready()
os.set_blocking(1, False)
while not told:
    try:
        os.write(1, b"still at it\r\n")
    except BlockingIOError:
        select.select([], [1], [], 0.01)
    except OSError:
        break
with contextlib.suppress(termios.error):
    termios.tcsetattr(1, termios.TCSADRAIN, modes)
os._exit(5)
"""
)

# Says nothing more, and leaves only when it is hung up on.
SILENT = (
    FAKE
    + r"""
signal.signal(signal.SIGHUP, lambda *_: os._exit(7))
ready()
while True:
    time.sleep(0.05)
"""
)

# Pays the hangup no heed. It leaves a mark once its terminal reads as closed, and goes when it is
# interrupted, which the proxy never does by itself.
LINGERING = (
    FAKE
    + r"""
signal.signal(signal.SIGHUP, signal.SIG_IGN)
signal.signal(signal.SIGINT, lambda *_: os._exit(9))
ready()
with contextlib.suppress(OSError):
    while os.read(0, 100):
        pass
pathlib.Path(os.environ["RC_CLIENT_HOME"], "closed").touch()
while True:
    time.sleep(0.05)
"""
)

# Prints and reads nothing until the whole paste has left the person's terminal, and then keeps what
# it was given.
PRINTING = (
    FAKE
    + r"""
home = pathlib.Path(os.environ["RC_CLIENT_HOME"])
ready()
while not (home / "pasted").exists():
    os.write(1, b"still at it\r\n" * 100)
given = b""
while not given.endswith(b"\r"):
    given += os.read(0, 65536)
(home / "given").write_bytes(given)
os._exit(5)
"""
)

# Does on Ctrl-Z as Claude Code does: says so, lets go of its terminal, and asks to be stopped until
# it is continued. While nothing stops it, it leaves a mark over and over. A chunk of keys is
# answered with the end of it.
SUSPENDING = (
    "import re, termios\nmodes = termios.tcgetattr(0)\n"
    + FAKE
    + r"""
def take(keys):
    if keys:
        os.write(1, b"got %s\r\n" % keys[-8:])
    if keys.endswith(b"quit"):
        os._exit(7)

awake = pathlib.Path(os.environ["RC_CLIENT_HOME"], "awake")
ready()
while True:
    first, *others = re.split(rb"\x1a|\x1b\[122;5u|\x1b\[27;5;122~", os.read(0, 65536))
    take(first)
    for keys in others:
        time.sleep(LETS_GO_AFTER)
        os.write(1, b"run fg\r\n")
        termios.tcsetattr(0, termios.TCSADRAIN, modes)
        time.sleep(HEARS_AFTER)
        continued = []
        signal.signal(signal.SIGCONT, lambda *_: continued.append(True))
        STOP
        while not continued:
            awake.touch()
            time.sleep(0.01)
        signal.signal(signal.SIGCONT, signal.SIG_DFL)
        tty.setraw(0, termios.TCSADRAIN)
        os.write(1, b"back in %dx%d\r\n" % os.get_terminal_size(0))
        take(keys)
"""
)
# How Claude Code stops: a newer one asks for it with its whole group, an older one stops itself.
ASKS, STOPS = "os.kill(0, signal.SIGTSTP)", "os.kill(os.getpid(), signal.SIGSTOP)"
# Waiting for SIGCONT like this, a program still counts as stopped on macOS once it goes on.
WAITS = (
    "signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGCONT]); "
    "continued.append(signal.sigwait([signal.SIGCONT])); "
    "signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGCONT])"
)


def _suspending(stop: str = ASKS, lets_go_after: float = 0.0, hears_after: float = 0.0) -> str:
    script = SUSPENDING.replace("STOP\n", f"{stop}\n")
    return f"LETS_GO_AFTER, HEARS_AFTER = {lets_go_after}, {hears_after}\n{script}"


# The shell of a terminal window: it leads the session, with the proxy in the foreground.
SHELL = r"""
import fcntl, subprocess, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
subprocess.run(sys.argv[1:], close_fds=False)
"""

# One with job control, as a person's is. When its job stops or ends, it takes the terminal back and
# says how it found it. It reads what to do with a stopped one as a line editor does, which has the
# terminal in a mode of its own.
JOB_SHELL = r"""
import fcntl, os, signal, subprocess, sys, termios, tty

def in_front():
    os.setpgid(0, 0)
    os.tcsetpgrp(0, os.getpid())
    signal.signal(signal.SIGTTOU, signal.SIG_DFL)

fcntl.ioctl(0, termios.TIOCSCTTY, 0)
signal.signal(signal.SIGTTOU, signal.SIG_IGN)
modes = termios.tcgetattr(0)
job = subprocess.Popen(sys.argv[1:], close_fds=False, preexec_fn=in_front).pid
line_mode = termios.ICANON | termios.ECHO | termios.ISIG
stops = 0
while True:
    _, status = os.waitpid(job, os.WUNTRACED)
    os.tcsetpgrp(0, os.getpgrp())
    found = "line" if termios.tcgetattr(0)[3] & line_mode == line_mode else "another"
    if not os.WIFSTOPPED(status):
        print(f"end in {found} mode", flush=True)
        sys.exit(os.waitstatus_to_exitcode(status))
    stops += 1
    print(f"stop {stops} in {found} mode", flush=True)
    tty.setcbreak(0)
    word = sys.stdin.readline().strip()
    if word == "fg":
        termios.tcsetattr(0, termios.TCSADRAIN, modes)
        os.tcsetpgrp(0, job)
    elif word == "kill":
        os.killpg(job, signal.SIGTERM)
    os.killpg(job, signal.SIGCONT)
"""
AS_A_JOB = ("-c", JOB_SHELL, sys.executable, *THE_PROXY)


def _deaf_to(*names: str) -> str:
    """A fake CLI that ignores these signals and never leaves by itself."""
    ignored = "".join(f"signal.signal(signal.{name}, signal.SIG_IGN)\n" for name in names)
    return f"{FAKE}{ignored}ready()\nwhile True:\n    time.sleep(0.05)\n"


def _with(**constants: float) -> tuple[str, str]:
    """How to start a proxy whose module has these constants, for a test that cannot wait as long
    as a person's CLI may take."""
    program = ["import sys", "from rc_client.channel import pty"]
    program += [f"pty.{name} = {value}" for name, value in constants.items()]
    return "-c", "\n".join([*program, "sys.exit(pty.main())"])


class Window:
    """A terminal window: the proxy in it, a fake CLI in the proxy, and neither left behind.

    Both inherit the writing end of a pipe that nothing is ever written to, so it reads as
    end-of-file once the last of them has gone.
    """

    def __init__(self, terminal: Terminal, home: Path) -> None:
        self.terminal = terminal
        self.cli = 0
        self._home = home
        self._started: subprocess.Popen[bytes] | None = None
        self._alive, self._held = os.pipe()

    async def open(
        self,
        script: str,
        *,
        proxy: Sequence[str] = THE_PROXY,
        stdin: int | None = None,
        leads_session: bool = False,
    ) -> subprocess.Popen[bytes]:
        """What was started in the window, once the CLI in it is up."""
        self._started = _spawn(
            self.terminal,
            self._home,
            script,
            proxy=proxy,
            stdin=stdin,
            leads_session=leads_session,
            keeps=(self._held,),
        )
        os.close(self._held)
        await self.terminal.until("ready", timeout=20)
        self.cli = self._pids()[0]
        return self._started

    def gone(self, timeout: float) -> bool:
        """Whether nothing of the proxy or its CLI is left, waited for this long."""
        return bool(select.select([self._alive], [], [], timeout)[0])

    async def status(self) -> int:
        """The proxy's exit status, once its CLI is gone as well."""
        assert self._started is not None
        status = await asyncio.to_thread(self._started.wait, 20)
        assert self.gone(20), "the proxy left its CLI behind"
        return status

    def clear(self) -> None:
        """Kill whatever a test that failed has left, by the pids the CLI gave."""
        if self._started is not None:
            if not self.gone(0):
                for pid in self._pids():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGKILL)
                self._started.kill()
            self._started.wait(5)
        os.close(self._alive)

    def _pids(self) -> list[int]:
        """The CLI's pid and the proxy's, or nothing when the CLI never came up."""
        said = re.search(r"pid (\d+) in (\d+) ready", self.terminal.text)
        return [int(pid) for pid in said.groups()] if said else []


@pytest.fixture
def window(short_dir: Path, terminal: Terminal) -> Iterator[Window]:  # noqa: F811
    built = Window(terminal, short_dir)
    try:
        yield built
    finally:
        built.clear()


@pytest.mark.parametrize(
    ("hangup", "stdin"),
    [(False, None), (True, None), (False, subprocess.DEVNULL)],
    ids=["alone", "with the shell's SIGHUP", "with no keyboard to read"],
)
async def test_a_closed_window_ends_a_cli_that_drains_its_output_on_the_way_out(
    window: Window, hangup: bool, stdin: int | None
) -> None:
    """The proxy had stopped reading a terminal it kept open: the CLI waited for its output to be
    taken, the proxy waited for the CLI, and both stayed for ever."""
    proxy = await window.open(CHATTY, stdin=stdin)
    window.terminal.hang_up()
    if hangup:
        proxy.send_signal(signal.SIGHUP)
    assert await window.status() == 5, "it left by itself; nothing had to end it"


async def test_a_closed_window_hangs_up_on_a_cli_that_says_nothing(window: Window) -> None:
    """Nothing is written that could fail, so only the keyboard's end says the window is gone."""
    await window.open(SILENT)
    window.terminal.hang_up()
    assert await window.status() == 7


@pytest.mark.parametrize(
    ("ignored", "term_limit", "status"),
    [
        (("SIGHUP",), 20.0, 128 + signal.SIGTERM),
        (("SIGHUP", "SIGTERM"), 0.2, 128 + signal.SIGKILL),
    ],
    ids=["told to go", "killed"],
)
async def test_a_cli_that_ignores_the_hangup_is_told_to_go_and_then_killed(
    window: Window, ignored: tuple[str, ...], term_limit: float, status: int
) -> None:
    limits = _with(LEAVE_LIMIT=0.2, TERM_LIMIT=term_limit, KILL_LIMIT=20.0)
    await window.open(_deaf_to(*ignored), proxy=limits)
    window.terminal.hang_up()
    assert await window.status() == status


async def test_only_signals_reach_a_cli_on_its_way_out(
    window: Window,
    short_dir: Path,  # noqa: F811
) -> None:
    """The daemon can no longer type into it, and what the proxy is sent is still passed on. A late
    change of window size has no terminal left to go to."""
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    try:
        proxy = await window.open(LINGERING)
        await _link_for(server)
        window.terminal.hang_up()
        await _until((short_dir / "closed").exists)
        await _until(lambda: not server.ptys.pids())
        assert (short_dir / "closed").exists() and server.ptys.pids() == []
        assert proxy.poll() is None, "it gives the CLI time to go by itself"
        proxy.send_signal(signal.SIGWINCH)
        proxy.send_signal(signal.SIGINT)
        assert await window.status() == 9
    finally:
        await server.stop()


@pytest.mark.parametrize("closed_by", ["its program", "its shell"])
async def test_nothing_of_a_window_outlives_it(window: Window, closed_by: str) -> None:
    """As a person's window ends: the shell dies of the hangup, and the proxy is an orphan with no
    terminal. On macOS the death of the shell alone takes the terminal away."""
    started_by_a_shell = ("-c", SHELL, sys.executable, *THE_PROXY)
    shell = await window.open(CHATTY, proxy=started_by_a_shell, leads_session=True)
    if closed_by == "its program":
        window.terminal.hang_up()
    else:
        shell.kill()
    assert window.gone(8), "well before anything would have been told to go"


@pytest.mark.parametrize(
    ("key", "cli"),
    [
        (b"\x1a", _suspending()),
        (b"\x1b[122;5u", _suspending()),
        (b"\x1b[27;5;122~", _suspending()),
        (b"\x1a", _suspending(STOPS)),
        (b"\x1a", _suspending(WAITS)),
        (b"\x1a", _suspending(lets_go_after=0.4)),
        (b"\x1a", _suspending(hears_after=0.4)),
    ],
    ids=[
        "the control byte",
        "the key's own sequence",
        "xterm's sequence",
        "a CLI that stops itself",
        "one that sleeps until it goes on",
        "one that takes its time",
        "one stopped before it can hear of fg",
    ],
)
async def test_ctrl_z_gives_the_person_their_shell_and_fg_the_cli_back(
    window: Window,
    short_dir: Path,  # noqa: F811
    key: bytes,
    cli: str,
) -> None:
    """The kernel ignores the stop a CLI in the proxy asks for, so it waited for a `fg` that nobody
    had a shell to type into, and the window could only be closed."""
    terminal = window.terminal
    await window.open(cli, proxy=AS_A_JOB, leads_session=True)
    terminal.type(b"before" + key + b"after")
    await terminal.until("stop 1 in line mode", timeout=20)
    (short_dir / "awake").unlink(missing_ok=True)
    await asyncio.sleep(0.2)
    assert not (short_dir / "awake").exists(), "nothing goes on in a CLI that is stopped"
    terminal.resize(120, 30)
    terminal.type(b"fg\n")
    await terminal.until("got after", timeout=20)
    assert "back in 120x30" in terminal.text
    terminal.type(b"quit")
    assert await window.status() == 7
    await terminal.until("end in line mode", timeout=20)
    said = re.findall("got before|run fg|stop .|back in|got after|got quit|end in", terminal.text)
    assert said == ["got before", "run fg", "stop 1", "back in", "got after", "got quit", "end in"]


async def test_what_a_cli_printed_before_it_stopped_comes_before_the_shell(window: Window) -> None:
    """It says last how to come back, and there may be more to print than one read takes."""
    says = "os.write(1, b'.' * 30000 + b'run fg')\nos.kill(os.getpid(), signal.SIGSTOP)\n"
    await window.open(f"{FAKE}ready()\n{says}", proxy=AS_A_JOB, leads_session=True)
    await window.terminal.until("stop 1 in line mode", timeout=20)
    assert "." * 30000 + "run fg" in window.terminal.text.split("stop 1")[0]


async def test_ctrl_z_does_nothing_to_a_cli_that_reads_it_as_any_other_key(window: Window) -> None:
    """Only the CLI knows what the key means in it, and one that stops lets go of its terminal."""
    reads = "while True:\n    os.write(1, b'got %s;' % os.read(0, 100).hex().encode())\n"
    in_a_shell = ("-c", JOB_SHELL, sys.executable, *_with(SUSPEND_LIMIT=0.3))
    await window.open(f"{FAKE}ready()\n{reads}", proxy=in_a_shell, leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("got 1a;", timeout=20)
    await asyncio.sleep(0.5)
    window.terminal.type(b"x")
    await window.terminal.until("got 78;", timeout=20)
    assert "stop 1" not in window.terminal.text


async def test_a_script_that_started_the_cli_stops_and_goes_on_with_it(window: Window) -> None:
    """The shell looks at the script, not at the proxy, to know that its job has stopped."""
    script = ("/bin/sh", "-c", '"$@"; exit $?', "sh", sys.executable, *THE_PROXY)
    await window.open(_suspending(), proxy=("-c", JOB_SHELL, *script), leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("stop 1 in line mode", timeout=20)
    window.terminal.type(b"fg\n")
    await window.terminal.until("back in", timeout=20)
    window.terminal.type(b"quit")
    assert await window.status() == 7


async def test_a_cli_behind_a_launcher_goes_on_as_well(window: Window) -> None:
    """The proxy knows only the program it started, and that may be one that starts the CLI."""
    starts = f"subprocess.run([sys.executable, '-c', {_suspending()!r}], close_fds=False)"
    launcher = f"import subprocess, sys\nsys.exit({starts}.returncode)\n"
    await window.open(launcher, proxy=AS_A_JOB, leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("stop 1 in line mode", timeout=20)
    window.terminal.type(b"fg\n")
    await window.terminal.until("back in", timeout=20)
    window.terminal.type(b"quit")
    assert await window.status() == 7


async def test_ctrl_z_with_no_shell_to_continue_the_job_is_over_at_once(window: Window) -> None:
    """In a window that runs only the CLI, or in a shell without job control, nobody types `fg`."""
    in_no_job = ("-c", SHELL, sys.executable, *THE_PROXY)
    await window.open(_suspending(), proxy=in_no_job, leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("back in 100x24", timeout=20)
    window.terminal.type(b"quit")
    await window.terminal.until("got quit", timeout=20)
    assert window.gone(20)


async def test_a_stopped_job_cannot_go_on_in_the_background(window: Window) -> None:
    """It needs the terminal, so `bg` stops it again. What it finds there is the line editor's, and
    not what it has to leave behind once it ends."""
    await window.open(_suspending(), proxy=AS_A_JOB, leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("stop 1 in line mode", timeout=20)
    window.terminal.type(b"bg\n")
    await window.terminal.until("stop 2 in", timeout=20)
    assert "back in" not in window.terminal.text
    window.terminal.type(b"fg\n")
    await window.terminal.until("back in", timeout=20)
    window.terminal.type(b"quit")
    assert await window.status() == 7
    await window.terminal.until("end in line mode", timeout=20)


async def test_a_stopped_job_can_be_ended_where_it_is(window: Window) -> None:
    """`kill %1` continues it in the background, where it must not wait for the terminal."""
    await window.open(_suspending(), proxy=AS_A_JOB, leads_session=True)
    window.terminal.type(b"\x1a")
    await window.terminal.until("stop 1 in line mode", timeout=20)
    window.terminal.type(b"kill\n")
    assert await window.status() in (128 + signal.SIGHUP, 128 + signal.SIGTERM)


@pytest.mark.parametrize("closed_by", ["its program", "its shell"])
async def test_a_window_closed_on_a_stopped_job_takes_the_cli_with_it(
    window: Window, closed_by: str
) -> None:
    """The kernel continues such a job to tell it, and it has to pass that on: macOS would leave the
    CLI asleep with its hangup unread."""
    shell = await window.open(SILENT, proxy=AS_A_JOB, leads_session=True)
    os.kill(window.cli, signal.SIGSTOP)
    await window.terminal.until("stop 1 in line mode", timeout=20)
    if closed_by == "its program":
        window.terminal.hang_up()
    else:
        shell.kill()
    assert window.gone(8), "well before anything would have been told to go"


async def test_the_daemon_is_refused_while_the_job_is_stopped_and_served_after_that(
    window: Window,
    short_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nobody answers it meanwhile. A key it sent then was meant for then, so it is never typed."""
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    try:
        await window.open(_suspending(), proxy=AS_A_JOB, leads_session=True)
        link = await _link_for(server)
        window.terminal.type(b"\x1a")
        await window.terminal.until("stop 1 in line mode", timeout=20)
        with monkeypatch.context() as patched:
            patched.setattr("rc_client.sessions.ptys.REQUEST_TIMEOUT", 0.2)
            with pytest.raises(TerminalSilent):
                await link.keys("late")
        assert server.ptys.get(window.cli) is link, "the session still has its terminal"
        continued = time.monotonic()
        window.terminal.type(b"fg\n")
        await _until(lambda: server.ptys.get(window.cli) not in (None, link), timeout=20)
        again = await _link_for(server)
        # Whoever typed `fg` was at the keyboard, so the device leaves it alone for a moment. The
        # request refused before that took twice this margin.
        assert (await again.state()).idle_for < time.monotonic() - continued + 0.1
        await window.terminal.until("back in", timeout=20)
        await again.keys("quit")
        assert await window.status() == 7
        assert "late" not in window.terminal.text
    finally:
        await server.stop()


async def test_a_ctrl_z_behind_a_long_paste_counts_from_when_the_cli_can_read_it(
    window: Window,
    short_dir: Path,  # noqa: F811
) -> None:
    """What is behind it waits until the CLI is back. A second one is dropped: it wants the same."""
    waits = 'while not pathlib.Path(os.environ["RC_CLIENT_HOME"], "pasted").exists():'
    cli = _suspending().replace("ready()\n", f"ready()\n{waits}\n    time.sleep(0.01)\n")
    in_a_shell = ("-c", JOB_SHELL, sys.executable, *_with(SUSPEND_LIMIT=0.3))
    await window.open(cli, proxy=in_a_shell, leads_session=True)
    pasted = b"x" * 66_000 + b"before\x1a" + b"y" * 66_000 + b"\x1aafter"
    assert await asyncio.to_thread(window.terminal.paste, pasted)
    await asyncio.sleep(0.5)
    (short_dir / "pasted").touch()
    await window.terminal.until("stop 1 in line mode", timeout=20)
    window.terminal.type(b"fg\n")
    await window.terminal.until("after\r\n", timeout=20)
    window.terminal.type(b"quit")
    assert await window.status() == 7
    assert window.terminal.text.count("run fg") == 1


async def test_a_long_paste_reaches_a_cli_that_prints_before_it_reads(
    window: Window,
    short_dir: Path,  # noqa: F811
) -> None:
    """The proxy waited for the CLI to read, and the CLI for the proxy to take what it printed."""
    pasted = bytes(range(32, 127)) * 700 + b"\r"
    await window.open(PRINTING)
    assert await asyncio.to_thread(window.terminal.paste, pasted)
    (short_dir / "pasted").touch()
    assert await window.status() == 5
    assert (short_dir / "given").read_bytes() == pasted


async def test_what_the_device_types_goes_after_what_the_person_typed(
    window: Window,
    short_dir: Path,  # noqa: F811
) -> None:
    """The answer says the keys are on their way, not that the CLI has read them. A key meant for
    the screen as it is (A63) is held back: what goes before it may change that screen."""
    pasted = b"x" * 66_000
    server = AttachServer(_socket_in(short_dir), RecordingSink())
    await server.start()
    try:
        await window.open(PRINTING)
        link = await _link_for(server)
        assert await asyncio.to_thread(window.terminal.paste, pasted)
        async with asyncio.timeout(20):
            while (await link.state()).draft < len(pasted):
                await asyncio.sleep(0.01)
        assert (await link.keys("then ")).sent
        # Every screen ends with nothing, so only what still waits can hold this one back.
        assert not (await link.keys_if_shown("never ", "")).sent
        await link.keys("this\r")
        (short_dir / "pasted").touch()
        assert await window.status() == 5
        assert (short_dir / "given").read_bytes() == pasted + b"then this\r"
    finally:
        await server.stop()


async def test_a_closed_window_hangs_up_on_a_cli_that_has_stopped_reading(window: Window) -> None:
    """With more typed than the CLI's terminal holds, the proxy waited for room and never saw the
    window go. However much is typed, it has to read on."""
    await window.open(SILENT)
    await asyncio.to_thread(window.terminal.paste, b"x" * 1_500_000, timeout=5)
    window.terminal.hang_up()
    assert await window.status() == 7


async def test_a_cli_that_gave_up_its_terminal_can_still_be_told_to_go(window: Window) -> None:
    """The proxy waited for it to end and heard nothing else. The person has their terminal back
    meanwhile, so that their Ctrl-C is a signal again."""
    quits = "signal.signal(signal.SIGTERM, lambda *_: os._exit(9))\nready()\nos.closerange(0, 3)\n"
    proxy = await window.open(f"{FAKE}{quits}while True:\n    time.sleep(0.05)\n")
    await _until(window.terminal.in_line_mode, timeout=20)
    assert window.terminal.in_line_mode()
    proxy.send_signal(signal.SIGTERM)
    assert await window.status() == 9


async def test_a_cli_that_gave_up_its_terminal_does_not_outlive_the_window(window: Window) -> None:
    """There is nothing left to read or write that would tell, only the hangup."""
    limits = _with(LEAVE_LIMIT=0.2, TERM_LIMIT=20.0)
    stays = _deaf_to("SIGHUP").replace("ready()\n", "ready()\nos.closerange(0, 3)\n")
    proxy = await window.open(stays, proxy=limits)
    await _until(window.terminal.in_line_mode, timeout=20)
    proxy.send_signal(signal.SIGHUP)
    assert await window.status() == 128 + signal.SIGTERM


async def test_a_program_left_on_the_clis_terminal_does_not_keep_the_prompt_away(
    window: Window,
) -> None:
    """On Linux that terminal stays open with it, so only the CLI's own end says that it is over.
    What the CLI printed until then is still shown."""
    leaves_one = r"""
ready()
if not os.fork():
    os.setsid()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    with contextlib.suppress(OSError):
        while os.read(0, 100):
            pass
    os._exit(0)
os.write(1, b"." * 30000 + b"the end")
os._exit(3)
"""
    await window.open(FAKE + leaves_one)
    assert await window.status() == 3
    await window.terminal.until("." * 30000 + "the end", timeout=20)


async def test_the_clis_own_side_of_its_terminal_still_blocks(window: Window) -> None:
    """Only the proxy's side does not. A CLI that found nothing to read, rather than waited for it,
    would take its input to be broken."""
    waits = "all(map(os.get_blocking, (0, 1, 2)))"
    await window.open(f"{FAKE}ready()\nraise SystemExit(6 if {waits} else 1)\n")
    assert await window.status() == 6


async def test_input_that_is_no_terminal_only_stops_being_read(window: Window) -> None:
    await window.open(f"{FAKE}ready()\nraise SystemExit(4)\n", stdin=subprocess.DEVNULL)
    assert await window.status() == 4


@pytest.fixture
def proxy_here(terminal: Terminal, monkeypatch: pytest.MonkeyPatch) -> PtyProxy:
    """A proxy in this process, with one terminal for both the person's and the CLI's."""
    with open(terminal.secondary, closefd=False) as shared:
        monkeypatch.setattr(sys, "stdin", shared)
        monkeypatch.setattr(sys, "stdout", shared)
        proxy = PtyProxy(["claude"])
    proxy.master = terminal.primary
    return proxy


def test_a_read_that_finds_nothing_is_the_end_of_neither_side(
    terminal: Terminal, proxy_here: PtyProxy
) -> None:
    """The person's terminal may have been left non-blocking by another program, and a CLI can
    discard what it printed before it is read. Taking that for an end would cost a session."""
    os.set_blocking(terminal.secondary, False)
    assert proxy_here._from_keyboard()
    assert proxy_here._from_child()


def test_a_signal_does_not_leave_the_persons_terminal_raw(
    terminal: Terminal, proxy_here: PtyProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last output may take a while to go out, and the CLI's end comes as a signal meanwhile."""
    set_modes = termios.tcsetattr
    tried: list[int] = []

    def interrupted_once(fd: int, when: int, modes: list[Any]) -> None:
        tried.append(fd)
        if len(tried) == 1:
            raise termios.error(errno.EINTR, "Interrupted system call")
        set_modes(fd, when, modes)

    proxy_here.raw_mode()
    assert not terminal.in_line_mode()
    monkeypatch.setattr(termios, "tcsetattr", interrupted_once)
    proxy_here.restore()
    assert terminal.in_line_mode()


@pytest.mark.parametrize(
    ("typed", "is_ctrl_z"),
    [
        (b"a\x1ab", True),
        (b"\x1b[122;5u", True),
        (b"\x1b[122;133u", True),
        (b"\x1b[1103::122;5u", True),
        (b"\x1b[27;5;122~", True),
        (b"z", False),
        (b"\x1b[1122;5u", False),
        (b"\x1b[1;5D", False),
    ],
    ids=[
        "among other keys",
        "its own sequence",
        "with Num Lock on",
        "on a Russian keyboard",
        "xterm's sequence",
        "a plain z",
        "another letter",
        "an arrow",
    ],
)
def test_ctrl_z_is_known_however_a_terminal_sends_it(
    terminal: Terminal, proxy_here: PtyProxy, typed: bytes, is_ctrl_z: bool
) -> None:
    tty.setraw(terminal.secondary)
    terminal.type(typed)
    assert proxy_here._from_keyboard()
    assert bool(proxy_here._ctrl_z_until) is is_ctrl_z


def test_only_a_cli_that_lets_go_of_its_terminal_for_good_has_stopped(
    terminal: Terminal, proxy_here: PtyProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An editor the CLI starts lets go of it for a moment as well, and the CLI does on its way out,
    long after a Ctrl-Z it paid no heed. What is typed while it stops is the shell's to read."""
    now = 100.0
    monkeypatch.setattr("rc_client.channel.pty.time", SimpleNamespace(monotonic=lambda: now))
    line_mode = termios.tcgetattr(terminal.secondary)
    tty.setraw(terminal.secondary)
    keyboard = proxy_here._stdin

    def modes(line: bool) -> None:
        if line:
            termios.tcsetattr(terminal.secondary, termios.TCSANOW, line_mode)
        else:
            tty.setraw(terminal.secondary)

    terminal.type(b"\x1a")
    assert proxy_here._from_keyboard()
    assert not proxy_here._has_let_go() and keyboard in proxy_here._sources(None)
    modes(line=True)
    assert not proxy_here._has_let_go() and keyboard not in proxy_here._sources(None)
    now += SUSPEND_SETTLE / 2
    modes(line=False)
    assert not proxy_here._has_let_go() and keyboard in proxy_here._sources(None)
    now += SUSPEND_SETTLE * 2
    modes(line=True)
    assert not proxy_here._has_let_go()
    now += SUSPEND_SETTLE * 2
    assert proxy_here._has_let_go()

    modes(line=False)
    now += SUSPEND_LIMIT * 2
    assert not proxy_here._has_let_go()
    modes(line=True)
    now += SUSPEND_SETTLE * 2
    assert not proxy_here._has_let_go() and keyboard in proxy_here._sources(None)


def test_the_relay_asks_for_room_only_while_something_waits_for_it(
    proxy_here: PtyProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There is room nearly always, so asking with nothing to give would never let it sleep."""
    asked: list[list[int]] = []

    class Asked(Exception):
        pass

    def select_once(sources: list[int], sinks: list[int], *_: object) -> None:
        asked.append(sinks)
        raise Asked

    monkeypatch.setattr("rc_client.channel.pty.select", SimpleNamespace(select=select_once))
    monkeypatch.setattr("rc_client.channel.pty._socket_path", lambda: None)
    for typed in (b"", b"more than there is room for"):
        proxy_here._untaken += typed
        with pytest.raises(Asked):
            proxy_here._relay(ProxyLink(4242))
    assert asked == [[], [proxy_here.master]]


@pytest.mark.parametrize(
    ("ending", "status"),
    [("raise SystemExit(3)", 3), ("os.kill(os.getpid(), signal.SIGKILL)", 128 + signal.SIGKILL)],
    ids=["exits", "is killed"],
)
async def test_a_cli_that_ends_by_itself_gives_its_own_status(
    window: Window, ending: str, status: int
) -> None:
    await window.open(f"{FAKE}ready()\n{ending}\n")
    assert await window.status() == status
