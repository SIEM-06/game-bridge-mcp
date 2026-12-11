"""Minecraft: Java Edition through RCON, the server's own remote console protocol.

Connection details come from the environment so the password never passes through the model:
MINECRAFT_RCON_PASSWORD (required), MINECRAFT_RCON_HOST (default 127.0.0.1),
MINECRAFT_RCON_PORT (default 25575).
"""

from __future__ import annotations

import os
import socket
import struct
from typing import Any

from ..adapter import ErrorCode, GameAdapter, GameError, Observation

TYPE_RESPONSE, TYPE_COMMAND, TYPE_LOGIN = 0, 2, 3
MAX_PAYLOAD = 1446  # limit for client -> server packets in the Minecraft implementation

# Commands that change who controls the server or stop it. Blocked unless the owner opts in.
ADMIN_COMMANDS = {
    "stop", "op", "deop", "ban", "ban-ip", "pardon", "pardon-ip", "kick", "whitelist",
    "save-off", "debug", "perf", "jfr", "publish", "transfer",
}  # fmt: skip
ENV_ALLOW_ADMIN = "GAME_BRIDGE_MINECRAFT_ALLOW_ADMIN"


class RconClient:
    """Minimal client for the Source RCON protocol as spoken by Minecraft servers."""

    def __init__(self, host: str, port: int, password: str, timeout: float = 5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.request_id = 0
        response_id, _, _ = self._roundtrip(TYPE_LOGIN, password)
        if response_id == -1:
            self.close()
            raise PermissionError("the server rejected the RCON password")

    def _read_exact(self, count: int) -> bytes:
        data = b""
        while len(data) < count:
            chunk = self.sock.recv(count - len(data))
            if not chunk:
                raise ConnectionError("the server closed the connection")
            data += chunk
        return data

    def _roundtrip(self, packet_type: int, body: str) -> tuple[int, int, str]:
        self.request_id += 1
        payload = struct.pack("<ii", self.request_id, packet_type) + body.encode("utf-8") + b"\x00\x00"
        self.sock.sendall(struct.pack("<i", len(payload)) + payload)
        (length,) = struct.unpack("<i", self._read_exact(4))
        if not 10 <= length <= 4096 + 10:
            raise ConnectionError(f"malformed RCON packet (length {length})")
        packet = self._read_exact(length)
        response_id, response_type = struct.unpack("<ii", packet[:8])
        return response_id, response_type, packet[8:-2].decode("utf-8", errors="replace")

    def command(self, text: str) -> str:
        return self._roundtrip(TYPE_COMMAND, text)[2]

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class MinecraftRcon(GameAdapter):
    name = "minecraft"
    title = "Minecraft: Java Edition (RCON)"
    description = (
        "Runs commands on a Minecraft Java server you operate, through its RCON console. "
        "Actions are server commands without the leading slash, for example 'list', "
        "'say hello', 'time set day', 'give @a minecraft:torch 16', 'setblock 0 64 0 minecraft:stone'. "
        "This is a command console: it cannot see the world or move a player like a human client."
    )
    options: dict[str, str] = {}

    client: RconClient | None = None

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if not os.environ.get("MINECRAFT_RCON_PASSWORD"):
            return False, "set MINECRAFT_RCON_PASSWORD (and enable-rcon=true in the server's server.properties)"
        return True, ""

    def start(self, **_: Any) -> None:
        host = os.environ.get("MINECRAFT_RCON_HOST", "127.0.0.1")
        try:
            port = int(os.environ.get("MINECRAFT_RCON_PORT", "25575"))
        except ValueError:
            raise GameError("MINECRAFT_RCON_PORT must be a number.", ErrorCode.GAME_UNAVAILABLE) from None
        self.allow_admin = os.environ.get(ENV_ALLOW_ADMIN, "") == "1"
        self.history: list[tuple[str, str]] = []
        self.address = f"{host}:{port}"
        try:
            self.client = RconClient(host, port, os.environ["MINECRAFT_RCON_PASSWORD"])
        except PermissionError as exc:
            raise GameError(f"Could not log in to {self.address}: {exc}.", ErrorCode.CONNECTION_FAILED) from None
        except OSError as exc:
            raise GameError(
                f"Could not reach a Minecraft RCON server at {self.address}: {exc}. "
                "Check that the server is running with enable-rcon=true.",
                ErrorCode.CONNECTION_FAILED,
            ) from None

    def _run(self, command: str) -> str:
        if self.client is None:
            raise GameError("The connection is closed. Start a new session with start_game.", ErrorCode.GAME_OVER)
        try:
            return self.client.command(command)
        except OSError as exc:
            self.close()
            raise GameError(f"Lost the connection to {self.address}: {exc}.", ErrorCode.CONNECTION_FAILED) from None

    def observe(self) -> Observation:
        if self.client is None:
            return Observation("Connection closed.", game_over=True, result="disconnected")
        lines = [f"server: {self.address}", f"players: {self._run('list') or '(no reply)'}"]
        if self.history:
            lines.append("recent commands:")
            for command, reply in self.history[-5:]:
                lines.append(f"  > {command}")
                lines.append(f"    {reply or '(no output)'}")
        return Observation("\n".join(lines))

    def legal_actions(self) -> None:
        return None

    def action_help(self) -> str:
        blocked = "" if self.allow_admin else (
            f" Server-control commands ({', '.join(sorted(ADMIN_COMMANDS))}) are blocked "
            f"unless the owner sets {ENV_ALLOW_ADMIN}=1."
        )  # fmt: skip
        return (
            "Send any Minecraft server command without the leading slash, for example "
            "'list', 'say hi', 'time set day', 'weather clear', 'tp Steve 0 80 0', "
            "'data get entity Steve Pos'. Use 'help' to ask the server for its command list." + blocked
        )

    def act(self, action: str) -> str:
        command = action.strip().lstrip("/").strip()
        if not command:
            raise GameError("Empty command.", ErrorCode.ILLEGAL_ACTION)
        if len(command.encode("utf-8")) > MAX_PAYLOAD:
            raise GameError(f"Command too long for RCON (limit {MAX_PAYLOAD} bytes).", ErrorCode.ILLEGAL_ACTION)
        # 'execute ... run <command>' can wrap any command, so check every command position.
        tokens = [t.lower().removeprefix("minecraft:") for t in command.split()]
        verbs = [tokens[0]] + [tokens[i + 1] for i, t in enumerate(tokens[:-1]) if t == "run"]
        verb = next((v for v in verbs if v in ADMIN_COMMANDS), None)
        if verb and not self.allow_admin:
            raise GameError(
                f"'{verb}' is a server-control command and is blocked. "
                f"The server owner can allow it by setting {ENV_ALLOW_ADMIN}=1.",
                ErrorCode.BLOCKED_ACTION, command=verb,
            )  # fmt: skip
        reply = self._run(command)
        self.history.append((command, reply))
        self.history = self.history[-20:]
        return f"> {command}\n{reply or '(no output)'}"

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None
