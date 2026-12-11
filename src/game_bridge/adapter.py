"""The adapter contract: everything a game has to implement to be playable over MCP."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class GameError(Exception):
    """A problem the player can act on: an illegal move, a bad option, a game that is over.

    The message is shown to the model as the tool error, so write it as advice.
    """


@dataclass
class Observation:
    """What the player can see right now."""

    text: str
    """Human readable view of the game: a board, a screen, a log."""

    game_over: bool = False
    result: str | None = None
    """Outcome once the game is over, for example "win", "loss", "draw"."""

    data: dict[str, Any] = field(default_factory=dict)
    """Small machine readable extras (a FEN string, a score, whose turn it is)."""


class GameAdapter(ABC):
    """One instance is one running game session.

    Subclass this, set the class attributes, implement the four abstract methods,
    and register the class (see docs/writing-an-adapter.md).
    """

    name: str = ""
    """Short id used by the model, for example "chess"."""

    title: str = ""
    description: str = ""
    """One or two sentences telling the model what the game is and how actions look."""

    options: dict[str, str] = {}
    """Option name -> description. These are the keyword arguments accepted by start()."""

    @classmethod
    def available(cls) -> tuple[bool, str]:
        """Whether the game can be started on this machine, and if not, why."""
        return True, ""

    @classmethod
    def note(cls) -> str:
        """Optional extra line for list_games, for example which servers or programs are configured."""
        return ""

    @abstractmethod
    def start(self, **options: Any) -> None:
        """Begin a new game. Raise GameError for bad options."""

    @abstractmethod
    def observe(self) -> Observation:
        """Return the current state without changing it."""

    @abstractmethod
    def legal_actions(self) -> list[str] | None:
        """Actions valid right now, or None when input is free-form text."""

    @abstractmethod
    def act(self, action: str) -> str:
        """Apply one action and return a short description of what happened.

        Raise GameError when the action is not allowed.
        """

    def action_help(self) -> str:
        """How to phrase actions. Shown when legal_actions() returns None."""
        return ""

    def close(self) -> None:
        """Release processes, sockets and files. Must be safe to call twice."""
