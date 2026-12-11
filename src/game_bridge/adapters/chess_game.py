"""Chess with full rules (via python-chess) against a built-in opponent or a UCI engine."""

from __future__ import annotations

import os
import random
import shutil
from typing import Any

from ..adapter import ErrorCode, GameAdapter, GameError, Observation

try:
    import chess
    import chess.engine
except ImportError:  # the 'chess' extra is optional
    chess = None  # type: ignore[assignment]

PIECE_VALUE = {1: 100, 2: 320, 3: 330, 4: 500, 5: 900, 6: 0}
MATE = 100_000


def _evaluate(board: "chess.Board") -> int:
    """Material plus a small bonus for central squares, from the side to move's view."""
    score = 0
    for square, piece in board.piece_map().items():
        file, rank = chess.square_file(square), chess.square_rank(square)
        centre = 6 - (abs(2 * file - 7) + abs(2 * rank - 7)) // 2
        value = PIECE_VALUE[piece.piece_type] + (centre * 4 if piece.piece_type != chess.KING else 0)
        score += value if piece.color == board.turn else -value
    return score


def _search(board: "chess.Board", depth: int, alpha: int, beta: int) -> int:
    if board.is_checkmate():
        return -MATE - depth
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_draw():
        return 0
    if depth == 0:
        return _evaluate(board)
    moves = sorted(board.legal_moves, key=board.is_capture, reverse=True)
    for move in moves:
        board.push(move)
        score = -_search(board, depth - 1, -beta, -alpha)
        board.pop()
        if score >= beta:
            return beta
        alpha = max(alpha, score)
    return alpha


def pick_move(board: "chess.Board", depth: int, rng: random.Random) -> "chess.Move":
    """Alpha-beta search to a fixed depth. Ties are broken at random so games vary."""
    best: list[chess.Move] = []
    best_score = -10 * MATE
    for move in board.legal_moves:
        board.push(move)
        score = -_search(board, depth - 1, -10 * MATE, 10 * MATE)
        board.pop()
        if score > best_score:
            best, best_score = [move], score
        elif score == best_score:
            best.append(move)
    return rng.choice(best)


def find_stockfish() -> str | None:
    return os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish")


class Chess(GameAdapter):
    name = "chess"
    title = "Chess"
    description = (
        "Standard chess with full rules. Actions are moves in SAN (Nf3, exd5, O-O, e8=Q) "
        "or UCI (g1f3, e7e8q). The opponent replies automatically after each of your moves."
    )
    options = {
        "color": "'white' (default) or 'black'. With black, the opponent moves first.",
        "opponent": (
            "'easy' (default), 'medium', 'random', 'stockfish' (needs Stockfish installed), "
            "or 'none' to play both sides yourself."
        ),
        "fen": "Optional starting position as a FEN string.",
        "seed": "Integer seed, for reproducible built-in opponents.",
        "think_time": "Seconds Stockfish may think per move (default 0.2).",
    }

    engine = None

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if chess is None:
            return False, "the chess library is missing; install with: pip install 'game-bridge-mcp[chess]'"
        return True, ""

    def start(
        self,
        color: str = "white",
        opponent: str = "easy",
        fen: str | None = None,
        seed: int | None = None,
        think_time: float = 0.2,
        **_: Any,
    ) -> None:
        if color not in ("white", "black"):
            raise GameError("color must be 'white' or 'black'.", ErrorCode.BAD_OPTION)
        if opponent not in ("easy", "medium", "random", "stockfish", "none"):
            raise GameError("opponent must be one of: easy, medium, random, stockfish, none.", ErrorCode.BAD_OPTION)
        try:
            self.board = chess.Board(fen) if fen else chess.Board()
        except ValueError as exc:
            raise GameError(f"Invalid FEN: {exc}", ErrorCode.BAD_OPTION) from None
        if not self.board.is_valid():
            raise GameError("That FEN describes an illegal position.", ErrorCode.BAD_OPTION)
        self.player = chess.WHITE if color == "white" else chess.BLACK
        self.opponent = opponent
        self.think_time = float(think_time)
        self.rng = random.Random(seed)
        self.san_log: list[str] = []
        self.first_move_number = self.board.fullmove_number
        self.first_move_white = self.board.turn == chess.WHITE
        self.resigned = False
        if opponent == "stockfish":
            path = find_stockfish()
            if not path:
                raise GameError(
                    "Stockfish was not found. Install it or set STOCKFISH_PATH, or pick another opponent.",
                    ErrorCode.GAME_UNAVAILABLE,
                )
            self.engine = chess.engine.SimpleEngine.popen_uci(path)
        self._opponent_turn()

    # -- helpers -----------------------------------------------------------

    def _over(self) -> bool:
        return self.resigned or self.board.is_game_over(claim_draw=True)

    def _push(self, move: "chess.Move") -> str:
        san = self.board.san(move)
        self.board.push(move)
        self.san_log.append(san)
        return san

    def _opponent_turn(self) -> str | None:
        if self.opponent == "none" or self._over() or self.board.turn == self.player:
            return None
        if self.opponent == "stockfish":
            move = self.engine.play(self.board, chess.engine.Limit(time=self.think_time)).move
        elif self.opponent == "random":
            move = self.rng.choice(list(self.board.legal_moves))
        else:
            move = pick_move(self.board, 1 if self.opponent == "easy" else 2, self.rng)
        return self._push(move)

    def _result(self) -> str | None:
        if self.resigned:
            return "loss (resigned)"
        outcome = self.board.outcome(claim_draw=True)
        if outcome is None:
            return None
        reason = outcome.termination.name.lower().replace("_", " ")
        if outcome.winner is None:
            return f"draw ({reason})"
        if self.opponent == "none":
            return f"{'white' if outcome.winner else 'black'} wins ({reason})"
        return f"{'win' if outcome.winner == self.player else 'loss'} ({reason})"

    def _movetext(self) -> str:
        """Recent moves with move numbers, correct even when the game started from a FEN."""
        number, white = self.first_move_number, self.first_move_white
        parts: list[str] = []
        for i, san in enumerate(self.san_log):
            if white:
                parts.append(f"{number}. {san}")
            else:
                parts.append(f"{number}... {san}" if i == 0 else san)
                number += 1
            white = not white
        return " ".join(parts[-12:])

    # -- adapter contract --------------------------------------------------

    def observe(self) -> Observation:
        flipped = self.player == chess.BLACK and self.opponent != "none"
        rows = str(self.board).split("\n")
        ranks = list(range(8, 0, -1))
        files = "a b c d e f g h"
        if flipped:
            rows = [row[::-1] for row in reversed(rows)]
            ranks.reverse()
            files = files[::-1]
        lines = [f"{rank} {row}" for rank, row in zip(ranks, rows)]
        lines.append(f"  {files}")
        lines.append("(uppercase = white, lowercase = black)")
        if self.san_log:
            lines.append(f"moves: {self._movetext()}")
        if self.board.is_check() and not self._over():
            lines.append("Check!")
        data = {
            "you": "both sides" if self.opponent == "none" else ("white" if self.player else "black"),
            "to_move": "white" if self.board.turn else "black",
            "fen": self.board.fen(),
        }
        return Observation("\n".join(lines), game_over=self._over(), result=self._result(), data=data)

    def legal_actions(self) -> list[str]:
        if self._over():
            return []
        return sorted(self.board.san(m) for m in self.board.legal_moves) + ["resign"]

    def act(self, action: str) -> str:
        if self._over():
            raise GameError("The game is over. Start a new one with start_game.", ErrorCode.GAME_OVER)
        action = action.strip()
        if action.lower() == "resign":
            self.resigned = True
            return "You resigned."
        try:
            move = self.board.parse_san(action)
        except ValueError:
            try:
                move = self.board.parse_uci(action.lower())
            except ValueError:
                raise GameError(
                    f"{action!r} is not a legal move here. Use list_actions to see the legal moves.",
                    ErrorCode.ILLEGAL_ACTION,
                ) from None
        played = self._push(move)
        reply = self._opponent_turn()
        return f"You played {played}." + (f" Opponent played {reply}." if reply else "")

    def close(self) -> None:
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:  # noqa: BLE001 - the engine may already be gone
                pass
            self.engine = None
