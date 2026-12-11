"""Keeps track of running games."""

from __future__ import annotations

import uuid
from typing import Any

from .adapter import ErrorCode, GameAdapter, GameError

MAX_SESSIONS = 16


class SessionManager:
    def __init__(self, adapters: dict[str, type[GameAdapter]]):
        self.adapters = adapters
        self.sessions: dict[str, GameAdapter] = {}

    def start(self, game: str, options: dict[str, Any] | None = None) -> tuple[str, GameAdapter]:
        cls = self.adapters.get(game)
        if cls is None:
            known = ", ".join(sorted(self.adapters)) or "none"
            raise GameError(
                f"Unknown game {game!r}. Available games: {known}.",
                ErrorCode.UNKNOWN_GAME, available_games=sorted(self.adapters),
            )  # fmt: skip
        ok, reason = cls.available()
        if not ok:
            raise GameError(f"{game} cannot be started here: {reason}", ErrorCode.GAME_UNAVAILABLE)
        if len(self.sessions) >= MAX_SESSIONS:
            raise GameError(
                f"Too many open games ({MAX_SESSIONS}). End one with end_game first.",
                ErrorCode.TOO_MANY_SESSIONS, open_sessions=list(self.sessions),
            )  # fmt: skip

        options = options or {}
        unknown = sorted(set(options) - set(cls.options))
        if unknown:
            accepted = ", ".join(sorted(cls.options)) or "none"
            raise GameError(
                f"Unknown option(s) for {game}: {', '.join(unknown)}. Accepted: {accepted}.",
                ErrorCode.BAD_OPTION, unknown_options=unknown, accepted_options=sorted(cls.options),
            )  # fmt: skip

        adapter = cls()
        try:
            adapter.start(**options)
        except Exception:
            adapter.close()
            raise
        session_id = uuid.uuid4().hex[:8]
        self.sessions[session_id] = adapter
        return session_id, adapter

    def get(self, session_id: str) -> GameAdapter:
        try:
            return self.sessions[session_id]
        except KeyError:
            open_ids = ", ".join(self.sessions) or "none"
            raise GameError(
                f"No game with session id {session_id!r}. Open sessions: {open_ids}.",
                ErrorCode.SESSION_NOT_FOUND, open_sessions=list(self.sessions),
            ) from None  # fmt: skip

    def end(self, session_id: str) -> GameAdapter:
        adapter = self.get(session_id)
        del self.sessions[session_id]
        adapter.close()
        return adapter

    def close_all(self) -> None:
        for session_id in list(self.sessions):
            self.sessions.pop(session_id).close()
