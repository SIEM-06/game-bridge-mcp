"""Tic-tac-toe. Small on purpose: this file is the template for writing your own adapter."""

from __future__ import annotations

import random
from typing import Any

from ..adapter import ErrorCode, GameAdapter, GameError, Observation

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def winner(cells: list[str]) -> str | None:
    for a, b, c in LINES:
        if cells[a] != " " and cells[a] == cells[b] == cells[c]:
            return cells[a]
    return None


def best_move(cells: list[str], me: str) -> int:
    """Perfect play by exhaustive search. The board is tiny, so this is instant."""
    other = "O" if me == "X" else "X"

    def score(turn: str) -> int:
        won = winner(cells)
        if won:
            return 1 if won == me else -1
        free = [i for i, c in enumerate(cells) if c == " "]
        if not free:
            return 0
        results = []
        for i in free:
            cells[i] = turn
            results.append(score(other if turn == me else me))
            cells[i] = " "
        return max(results) if turn == me else min(results)

    best, best_score = -1, -2
    for i in [i for i, c in enumerate(cells) if c == " "]:
        cells[i] = me
        s = score(other)
        cells[i] = " "
        if s > best_score:
            best, best_score = i, s
    return best


class TicTacToe(GameAdapter):
    name = "tictactoe"
    title = "Tic-tac-toe"
    description = "Three in a row on a 3x3 board. You are X and move first. Actions are cell numbers 1-9."
    options = {
        "opponent": "'perfect' (default, never loses) or 'random'.",
        "seed": "Integer seed for the random opponent, for reproducible games.",
    }

    def start(self, opponent: str = "perfect", seed: int | None = None, **_: Any) -> None:
        if opponent not in ("perfect", "random"):
            raise GameError("opponent must be 'perfect' or 'random'.", ErrorCode.BAD_OPTION)
        self.opponent = opponent
        self.rng = random.Random(seed)
        self.cells = [" "] * 9

    def _result(self) -> str | None:
        won = winner(self.cells)
        if won:
            return "win" if won == "X" else "loss"
        return "draw" if " " not in self.cells else None

    def observe(self) -> Observation:
        shown = [c if c != " " else str(i + 1) for i, c in enumerate(self.cells)]
        rows = [" " + " | ".join(shown[r : r + 3]) for r in (0, 3, 6)]
        result = self._result()
        return Observation(text="\n-----------\n".join(rows), game_over=result is not None, result=result)

    def legal_actions(self) -> list[str]:
        if self._result():
            return []
        return [str(i + 1) for i, c in enumerate(self.cells) if c == " "]

    def act(self, action: str) -> str:
        legal = self.legal_actions()
        if not legal:
            raise GameError("The game is over. Start a new one with start_game.", ErrorCode.GAME_OVER)
        action = action.strip()
        if action not in legal:
            raise GameError(f"{action!r} is not a free cell. Free cells: {', '.join(legal)}.", ErrorCode.ILLEGAL_ACTION)
        self.cells[int(action) - 1] = "X"
        if self._result():
            return f"You played {action}."
        if self.opponent == "perfect":
            reply = best_move(self.cells, "O")
        else:
            reply = self.rng.choice([i for i, c in enumerate(self.cells) if c == " "])
        self.cells[reply] = "O"
        return f"You played {action}. Opponent played {reply + 1}."
