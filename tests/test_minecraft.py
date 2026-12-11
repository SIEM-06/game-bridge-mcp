import socket
import struct
import threading

import pytest

from game_bridge import GameError
from game_bridge.adapters.minecraft_rcon import MinecraftRcon

PASSWORD = "hunter2"


class FakeRconServer:
    """Speaks the RCON wire protocol the way a Minecraft server does, for one client."""

    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.commands = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        conn, _ = self.listener.accept()
        with conn:
            while True:
                header = conn.recv(4)
                if len(header) < 4:
                    return
                (length,) = struct.unpack("<i", header)
                packet = b""
                while len(packet) < length:
                    packet += conn.recv(length - len(packet))
                request_id, packet_type = struct.unpack("<ii", packet[:8])
                body = packet[8:-2].decode()
                if packet_type == 3:
                    reply_id, reply = (request_id if body == PASSWORD else -1), ""
                    reply_type = 2
                else:
                    self.commands.append(body)
                    reply_id, reply_type = request_id, 0
                    reply = {
                        "list": "There are 1 of a max of 20 players online: Steve",
                        "time set day": "Set the time to 1000",
                    }.get(body, f"Unknown or incomplete command: {body}")
                payload = struct.pack("<ii", reply_id, reply_type) + reply.encode() + b"\x00\x00"
                conn.sendall(struct.pack("<i", len(payload)) + payload)


@pytest.fixture
def server(monkeypatch):
    fake = FakeRconServer()
    monkeypatch.setenv("MINECRAFT_RCON_HOST", "127.0.0.1")
    monkeypatch.setenv("MINECRAFT_RCON_PORT", str(fake.port))
    monkeypatch.setenv("MINECRAFT_RCON_PASSWORD", PASSWORD)
    monkeypatch.delenv("GAME_BRIDGE_MINECRAFT_ALLOW_ADMIN", raising=False)
    yield fake
    fake.listener.close()


def test_unavailable_without_password(monkeypatch):
    monkeypatch.delenv("MINECRAFT_RCON_PASSWORD", raising=False)
    assert MinecraftRcon.available()[0] is False


def test_commands_round_trip(server):
    game = MinecraftRcon()
    game.start()
    assert "Set the time to 1000" in game.act("/time set day")
    obs = game.observe()
    assert "Steve" in obs.text and "> time set day" in obs.text
    assert server.commands == ["time set day", "list"]
    game.close()
    assert game.observe().game_over


def test_wrong_password(server, monkeypatch):
    monkeypatch.setenv("MINECRAFT_RCON_PASSWORD", "wrong")
    with pytest.raises(GameError, match="password"):
        MinecraftRcon().start()


def test_admin_commands_blocked_by_default(server):
    game = MinecraftRcon()
    game.start()
    for command in ["stop", "/op Steve", "minecraft:ban Steve", "execute as @a run stop"]:
        with pytest.raises(GameError, match="blocked") as blocked:
            game.act(command)
        assert blocked.value.code == "blocked_action"
    assert server.commands == []
    game.close()


def test_admin_commands_can_be_enabled(server, monkeypatch):
    monkeypatch.setenv("GAME_BRIDGE_MINECRAFT_ALLOW_ADMIN", "1")
    game = MinecraftRcon()
    game.start()
    game.act("kick Steve")
    assert server.commands == ["kick Steve"]
    game.close()


def test_unreachable_server(monkeypatch):
    monkeypatch.setenv("MINECRAFT_RCON_PASSWORD", PASSWORD)
    monkeypatch.setenv("MINECRAFT_RCON_HOST", "127.0.0.1")
    monkeypatch.setenv("MINECRAFT_RCON_PORT", "1")
    with pytest.raises(GameError, match="Could not reach") as unreachable:
        MinecraftRcon().start()
    assert unreachable.value.code == "connection_failed"
