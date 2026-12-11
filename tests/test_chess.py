import pytest

chess = pytest.importorskip("chess")

from game_bridge import GameError  # noqa: E402
from game_bridge.adapters.chess_game import Chess  # noqa: E402


def test_opening_move_gets_a_reply():
    game = Chess()
    game.start(seed=1)
    assert "e4" in game.legal_actions()
    message = game.act("e4")
    assert message.startswith("You played e4. Opponent played ")
    obs = game.observe()
    assert obs.data["to_move"] == "white"
    assert "1. e4" in obs.text


def test_accepts_uci_and_rejects_illegal():
    game = Chess()
    game.start(opponent="none")
    assert game.act("g1f3") == "You played Nf3."
    with pytest.raises(GameError) as illegal:
        game.act("Ke2")
    assert illegal.value.code == "illegal_action"
    with pytest.raises(GameError):
        game.act("hello")


def test_playing_black_lets_opponent_start_and_flips_board():
    game = Chess()
    game.start(color="black", seed=3)
    obs = game.observe()
    assert obs.data["to_move"] == "black"
    assert obs.text.splitlines()[0].startswith("1 ")
    assert "h g f e d c b a" in obs.text


def test_checkmate_is_reported_as_a_win():
    game = Chess()
    game.start(opponent="none")
    for move in ["f3", "e5", "g4"]:
        game.act(move)
    game.act("Qh4#")
    obs = game.observe()
    assert obs.game_over and obs.result == "black wins (checkmate)"
    assert game.legal_actions() == []
    with pytest.raises(GameError) as over:
        game.act("a3")
    assert over.value.code == "game_over"


def test_engine_finds_mate_in_one():
    game = Chess()
    # Black to move; the medium opponent (white is the player) must find Qh4#.
    game.start(opponent="medium", fen="rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq - 0 2", seed=0)
    game.act("g4")
    obs = game.observe()
    assert obs.game_over and obs.result == "loss (checkmate)"


def test_move_numbers_from_fen_and_resign():
    game = Chess()
    game.start(opponent="none", fen="4k3/8/8/8/8/8/4P3/4K3 b - - 0 30")
    game.act("Kd7")
    game.act("e4")
    assert "30... Kd7 31. e4" in game.observe().text
    game.act("resign")
    assert game.observe().game_over


def test_bad_options():
    with pytest.raises(GameError):
        Chess().start(color="green")
    with pytest.raises(GameError) as bad:
        Chess().start(fen="not a fen")
    assert bad.value.code == "bad_option"
