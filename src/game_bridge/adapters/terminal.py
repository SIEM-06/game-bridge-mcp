"""Bridge to any game that runs in a terminal: text adventures, roguelikes, your own scripts.

The game runs in a pseudo-terminal, so it behaves exactly as it would for a person.
Which programs may be launched is decided by whoever runs the server, never by the model:
only games named in the GAME_BRIDGE_TERMINAL_GAMES environment variable can be started.
"""

from __future__ import annotations

import json
import os
import re
import select
import shlex
import signal
import struct
import subprocess
import time
from typing import Any

from ..adapter import ErrorCode, GameAdapter, GameError, Observation

try:
    import fcntl
    import pty
    import termios
except ImportError:  # Windows has no pseudo-terminals of this kind
    pty = None  # type: ignore[assignment]

import pyte

ENV_GAMES = "GAME_BRIDGE_TERMINAL_GAMES"
ROWS, COLS = 24, 80
SETTLE_SECONDS = 0.25
MAX_WAIT_SECONDS = 3.0
MAX_LOG_LINES = 60

KEYS = {
    "enter": "\r", "space": " ", "tab": "\t", "escape": "\x1b", "esc": "\x1b", "backspace": "\x7f",
    "up": "\x1b[A", "down": "\x1b[B", "right": "\x1b[C", "left": "\x1b[D",
    "home": "\x1b[H", "end": "\x1b[F", "pageup": "\x1b[5~", "pagedown": "\x1b[6~", "delete": "\x1b[3~",
}  # fmt: skip

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][0-9A-B]|\x1b[=>]|\x1b\][^\x07]*\x07")
FULL_SCREEN = re.compile(r"\x1b\[\??(1049h|47h|\d+;\d+H|2J)")


def configured_games() -> dict[str, dict[str, Any]]:
    """Parse GAME_BRIDGE_TERMINAL_GAMES: {"name": "command"} or {"name": {"command": ..., "cwd": ..., "mode": ...}}."""
    raw = os.environ.get(ENV_GAMES, "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GameError(f"{ENV_GAMES} is not valid JSON: {exc}", ErrorCode.GAME_UNAVAILABLE) from None
    if not isinstance(parsed, dict):
        raise GameError(
            f"{ENV_GAMES} must be a JSON object mapping game names to commands.", ErrorCode.GAME_UNAVAILABLE
        )
    games = {}
    for name, entry in parsed.items():
        if isinstance(entry, str):
            entry = {"command": entry}
        if not isinstance(entry, dict) or not entry.get("command"):
            raise GameError(f"{ENV_GAMES}: entry {name!r} needs a command.", ErrorCode.GAME_UNAVAILABLE)
        games[name] = entry
    return games


class Terminal(GameAdapter):
    name = "terminal"
    title = "Terminal game bridge"
    description = (
        "Plays a terminal program the server owner has allowed (text adventures, roguelikes, scripts). "
        "Send a line of text as the action, or 'key:<name>' for a single key, or 'keys:<chars>' "
        "for raw characters without Enter."
    )
    options = {"program": "Which configured program to launch (optional when only one is configured)."}

    process: subprocess.Popen | None = None
    master: int | None = None

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if pty is None:
            return False, "pseudo-terminals are not supported on this operating system (use WSL on Windows)"
        try:
            games = configured_games()
        except GameError as exc:
            return False, str(exc)
        if not games:
            return False, f"no programs configured; set {ENV_GAMES}, for example {{\"adventure\": \"adventure\"}}"
        return True, ""

    @classmethod
    def note(cls) -> str:
        try:
            names = sorted(configured_games())
        except GameError:
            return ""
        return f"configured programs: {', '.join(names)}" if names else ""

    def start(self, program: str | None = None, **_: Any) -> None:
        games = configured_games()
        if program is None and len(games) == 1:
            program = next(iter(games))
        if program not in games:
            raise GameError(
                f"Choose a program with the 'program' option. Configured: {', '.join(sorted(games))}.",
                ErrorCode.BAD_OPTION, configured_programs=sorted(games),
            )  # fmt: skip
        entry = games[program]
        self.program = program
        self.mode = entry.get("mode", "auto")
        if self.mode not in ("auto", "screen", "lines"):
            raise GameError(
                f"{ENV_GAMES}: mode for {program!r} must be auto, screen or lines.", ErrorCode.GAME_UNAVAILABLE
            )

        self.screen = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.log: list[str] = []
        self.full_screen = self.mode == "screen"

        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        env = dict(os.environ, TERM="linux", COLUMNS=str(COLS), LINES=str(ROWS))
        env.pop(ENV_GAMES, None)
        try:
            self.process = subprocess.Popen(
                shlex.split(entry["command"]),
                stdin=slave, stdout=slave, stderr=slave,
                cwd=entry.get("cwd") or None, env=env, start_new_session=True, close_fds=True,
            )  # fmt: skip
        except OSError as exc:
            os.close(master)
            os.close(slave)
            raise GameError(f"Could not launch {program!r}: {exc}", ErrorCode.CONNECTION_FAILED) from None
        os.close(slave)
        self.master = master
        self._pump()

    def _alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def _pump(self) -> None:
        """Read output until the program goes quiet, then stop. Games do not signal 'your turn'."""
        deadline = time.monotonic() + MAX_WAIT_SECONDS
        chunks: list[bytes] = []
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.master], [], [], SETTLE_SECONDS)
            if not ready:
                if chunks or not self._alive():
                    break
                continue
            try:
                data = os.read(self.master, 65536)
            except OSError:  # the program exited and closed the terminal
                break
            if not data:
                break
            chunks.append(data)
        raw = b"".join(chunks)
        if not raw:
            return
        self.stream.feed(raw)
        text = raw.decode("utf-8", errors="replace")
        if self.mode == "auto" and FULL_SCREEN.search(text):
            self.full_screen = True
        clean = ANSI.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
        self.log += [line.rstrip() for line in clean.split("\n")]
        self.log = self.log[-MAX_LOG_LINES:]

    def observe(self) -> Observation:
        if self.full_screen:
            lines = [line.rstrip() for line in self.screen.display]
            while lines and not lines[-1]:
                lines.pop()
        else:
            lines = list(self.log)
            while lines and not lines[0]:
                lines.pop(0)
        over = not self._alive()
        result = f"program exited with code {self.process.returncode}" if over else None
        return Observation("\n".join(lines) or "(no output yet)", game_over=over, result=result,
                           data={"program": self.program})  # fmt: skip

    def legal_actions(self) -> None:
        return None

    def action_help(self) -> str:
        return (
            "Free-form input. Send a line of text (Enter is added for you), "
            "'key:<name>' for one key (" + ", ".join(sorted(KEYS)) + ", or ctrl+<letter>), "
            "or 'keys:<chars>' to type characters without Enter (useful for single-key games)."
        )

    def act(self, action: str) -> str:
        if not self._alive():
            raise GameError("The program has exited. Start a new session with start_game.", ErrorCode.GAME_OVER)
        if action.startswith("key:"):
            name = action[4:].strip().lower()
            if name.startswith("ctrl+") and len(name) == 6 and name[5].isalpha():
                payload = chr(ord(name[5]) - 96)
            elif name in KEYS:
                payload = KEYS[name]
            else:
                raise GameError(
                    f"Unknown key {name!r}. Known keys: {', '.join(sorted(KEYS))}, ctrl+<letter>.",
                    ErrorCode.ILLEGAL_ACTION, known_keys=sorted(KEYS),
                )  # fmt: skip
            what = f"Pressed {name}."
        elif action.startswith("keys:"):
            payload = action[5:]
            what = f"Typed {payload!r}."
        else:
            payload = action + "\r"
            what = f"Sent {action!r}."
        if not self.full_screen:
            self.log = []  # show only what this action produced
        os.write(self.master, payload.encode())
        self._pump()
        return what

    def close(self) -> None:
        if self.process is not None:
            if self.process.poll() is None:
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                    self.process.wait(timeout=2)
                except (ProcessLookupError, PermissionError):
                    pass
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait()
            self.process = None
        if self.master is not None:
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = None
