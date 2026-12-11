"""The MCP server: seven generic tools that work for every game adapter."""

from __future__ import annotations

import atexit
from typing import Any

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server
    from mcp.server.fastmcp.exceptions import ToolError

from .adapter import GameAdapter, GameError
from .registry import discover
from .sessions import SessionManager

INSTRUCTIONS = """\
This server lets you play games. Typical loop:
1. list_games to see what is available and which options each game takes.
2. start_game to open a session. Keep the session id.
3. Read the state, pick a move, call send_action. Repeat until the game is over.
4. end_game when you are done, so the game's process or connection is released.
Use list_actions when you are unsure what is legal. Never guess a session id."""

MAX_LISTED_ACTIONS = 200


def _render(session_id: str, adapter: GameAdapter, headline: str = "") -> str:
    obs = adapter.observe()
    lines = [f"session: {session_id}", f"game: {adapter.name}"]
    if obs.game_over:
        lines.append(f"status: game over ({obs.result or 'no result'})")
    else:
        lines.append("status: in progress")
    for key, value in obs.data.items():
        lines.append(f"{key}: {value}")
    if headline:
        lines += ["", headline]
    lines += ["", obs.text]
    return "\n".join(lines)


def _render_actions(adapter: GameAdapter) -> str:
    actions = adapter.legal_actions()
    if actions is None:
        return adapter.action_help() or "This game takes free-form text actions."
    if not actions:
        return "No legal actions (the game is over or it is not your turn)."
    shown = actions[:MAX_LISTED_ACTIONS]
    more = f" (showing the first {len(shown)})" if len(actions) > len(shown) else ""
    return f"{len(actions)} legal actions{more}: " + ", ".join(shown)


def build_server(manager: SessionManager | None = None, load_errors: dict[str, str] | None = None) -> Any:
    if manager is None:
        adapters, load_errors = discover()
        manager = SessionManager(adapters)
    load_errors = load_errors or {}

    server = _Server("game-bridge", instructions=INSTRUCTIONS)

    @server.tool()
    def list_games() -> str:
        """List the games this server can connect to, with their start options."""
        blocks = []
        for name in sorted(manager.adapters):
            cls = manager.adapters[name]
            ok, reason = cls.available()
            block = [f"{name}: {cls.title}", f"  {cls.description}"]
            block.append("  available: yes" if ok else f"  available: no ({reason})")
            if cls.note():
                block.append(f"  {cls.note()}")
            for option, help_text in cls.options.items():
                block.append(f"  option {option}: {help_text}")
            blocks.append("\n".join(block))
        for spec, error in load_errors.items():
            blocks.append(f"(adapter {spec} failed to load: {error})")
        return "\n\n".join(blocks) or "No games are installed."

    @server.tool()
    def start_game(game: str, options: dict[str, Any] | None = None) -> str:
        """Start a new game and return its session id and first state.

        game: a name from list_games. options: that game's start options, if any.
        """
        try:
            session_id, adapter = manager.start(game, options)
            return _render(session_id, adapter, "Game started.") + "\n\n" + _render_actions(adapter)
        except GameError as exc:
            raise ToolError(str(exc)) from None

    @server.tool()
    def get_state(session_id: str) -> str:
        """Show the current state of a running game without changing it."""
        try:
            return _render(session_id, manager.get(session_id))
        except GameError as exc:
            raise ToolError(str(exc)) from None

    @server.tool()
    def list_actions(session_id: str) -> str:
        """List the actions that are legal right now, or explain the free-form input format."""
        try:
            return _render_actions(manager.get(session_id))
        except GameError as exc:
            raise ToolError(str(exc)) from None

    @server.tool()
    def send_action(session_id: str, action: str) -> str:
        """Play one action (a move, a command, a key press) and return the new state."""
        try:
            adapter = manager.get(session_id)
            outcome = adapter.act(action)
            return _render(session_id, adapter, outcome)
        except GameError as exc:
            raise ToolError(str(exc)) from None

    @server.tool()
    def list_sessions() -> str:
        """List the games that are currently open."""
        if not manager.sessions:
            return "No open games."
        rows = []
        for session_id, adapter in manager.sessions.items():
            obs = adapter.observe()
            status = f"game over ({obs.result})" if obs.game_over else "in progress"
            rows.append(f"{session_id}: {adapter.name}, {status}")
        return "\n".join(rows)

    @server.tool()
    def end_game(session_id: str) -> str:
        """Close a game and release its process or connection."""
        try:
            adapter = manager.end(session_id)
            return f"Closed {adapter.name} session {session_id}."
        except GameError as exc:
            raise ToolError(str(exc)) from None

    atexit.register(manager.close_all)
    return server


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
