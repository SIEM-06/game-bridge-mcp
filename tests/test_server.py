"""End-to-end: start the real server as a subprocess and talk raw MCP JSON-RPC over stdio."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from game_bridge import GameAdapter, GameError, Observation
from game_bridge.registry import discover
from game_bridge.sessions import SessionManager

SRC = str(Path(__file__).parent.parent / "src")


class Client:
    def __init__(self, extra_env=None):
        env = dict(os.environ, PYTHONPATH=SRC, **(extra_env or {}))
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "game_bridge"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env,
        )  # fmt: skip
        self.next_id = 0
        self.request("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        })  # fmt: skip
        self.notify("notifications/initialized")

    def notify(self, method, params=None):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params or {}}) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()
        while True:
            reply = json.loads(self.proc.stdout.readline())
            if reply.get("id") == self.next_id:
                return reply

    def call(self, tool, **arguments):
        result = self.request("tools/call", {"name": tool, "arguments": arguments})["result"]
        text = "\n".join(c["text"] for c in result["content"] if c["type"] == "text")
        return text, result.get("isError", False)

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


@pytest.fixture
def client():
    c = Client()
    yield c
    c.close()


def test_tools_are_listed(client):
    tools = {t["name"] for t in client.request("tools/list")["result"]["tools"]}
    assert tools == {
        "list_games", "start_game", "get_state", "list_actions", "send_action", "list_sessions", "end_game",
    }  # fmt: skip


def test_full_game_over_mcp(client):
    text, error = client.call("list_games")
    assert not error and "tictactoe" in text and "minecraft" in text

    text, error = client.call("start_game", game="tictactoe", options={"opponent": "random", "seed": 1})
    assert not error and "Game started." in text
    session = text.splitlines()[0].removeprefix("session: ")

    for _ in range(5):
        actions, _ = client.call("list_actions", session_id=session)
        if "No legal actions" in actions:
            break
        move = actions.split(": ")[1].split(", ")[0]
        text, error = client.call("send_action", session_id=session, action=move)
        assert not error
    assert "status: game over" in text

    listing, _ = client.call("list_sessions")
    assert session in listing
    text, error = client.call("end_game", session_id=session)
    assert not error and "Closed" in text
    assert client.call("list_sessions")[0] == "No open games."


def test_errors_are_tool_errors_with_advice(client):
    text, error = client.call("start_game", game="pong")
    assert error and "Available games" in text
    text, error = client.call("get_state", session_id="nope")
    assert error and "No game with session id" in text
    text, error = client.call("start_game", game="tictactoe", options={"oponent": "random"})
    assert error and "Unknown option" in text


class Counter(GameAdapter):
    name = "counter"
    title = "Counter"
    description = "Count to three."
    options = {}

    def start(self, **_):
        self.n = 0

    def observe(self):
        return Observation(f"n = {self.n}", game_over=self.n >= 3, result="win" if self.n >= 3 else None)

    def legal_actions(self):
        return [] if self.n >= 3 else ["inc"]

    def act(self, action):
        if action != "inc":
            raise GameError("Only 'inc' is allowed.")
        self.n += 1
        return "Incremented."


def test_third_party_adapter_via_environment(monkeypatch):
    monkeypatch.setenv("GAME_BRIDGE_ADAPTERS", "test_server:Counter, missing.module:Nope")
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    adapters, errors = discover()
    assert "counter" in adapters and "missing.module:Nope" in errors
    manager = SessionManager(adapters)
    session_id, game = manager.start("counter")
    for _ in range(3):
        game.act("inc")
    assert game.observe().result == "win"
    manager.end(session_id)
    assert manager.sessions == {}
