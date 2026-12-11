import random

import pytest

from game_bridge import GameError
from game_bridge.adapters.tictactoe import TicTacToe


def test_board_and_moves():
    game = TicTacToe()
    game.start()
    assert game.legal_actions() == [str(i) for i in range(1, 10)]
    message = game.act("5")
    assert "You played 5" in message and "Opponent played" in message
    assert len(game.legal_actions()) == 7
    assert "X" in game.observe().text and "O" in game.observe().text


def test_rejects_taken_cell_and_garbage():
    game = TicTacToe()
    game.start()
    game.act("5")
    with pytest.raises(GameError) as taken:
        game.act("5")
    assert taken.value.code == "illegal_action"
    with pytest.raises(GameError):
        game.act("banana")
    with pytest.raises(GameError) as bad:
        TicTacToe().start(opponent="grandmaster")
    assert bad.value.code == "bad_option"


def test_perfect_opponent_never_loses():
    for seed in range(40):
        rng = random.Random(seed)
        game = TicTacToe()
        game.start(opponent="perfect")
        while not game.observe().game_over:
            game.act(rng.choice(game.legal_actions()))
        assert game.observe().result in ("loss", "draw")


def test_can_beat_random_opponent_eventually():
    results = set()
    for seed in range(30):
        game = TicTacToe()
        game.start(opponent="random", seed=seed)
        while not game.observe().game_over:
            game.act(game.legal_actions()[0])
        results.add(game.observe().result)
    assert "win" in results
