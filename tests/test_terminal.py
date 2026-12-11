import json
import sys
from pathlib import Path

import pytest

from game_bridge import GameError
from game_bridge.adapters import terminal
from game_bridge.adapters.terminal import Terminal

pytestmark = pytest.mark.skipif(terminal.pty is None, reason="needs a POSIX pseudo-terminal")

GUESS = Path(__file__).parent.parent / "examples" / "number_guess.py"


@pytest.fixture
def guess_game(monkeypatch):
    monkeypatch.setenv(terminal.ENV_GAMES, json.dumps({"guess": f"{sys.executable} {GUESS} 7"}))
    game = Terminal()
    yield game
    game.close()


def test_unavailable_without_configuration(monkeypatch):
    monkeypatch.delenv(terminal.ENV_GAMES, raising=False)
    ok, reason = Terminal.available()
    assert not ok and terminal.ENV_GAMES in reason


def test_only_configured_programs_can_start(guess_game):
    with pytest.raises(GameError):
        guess_game.start(program="/bin/sh")


def test_plays_number_guess_to_the_end(guess_game):
    guess_game.start()
    assert "between 1 and 100" in guess_game.observe().text
    low, high = 1, 100
    for _ in range(10):
        guess = (low + high) // 2
        guess_game.act(str(guess))
        text = guess_game.observe().text
        if "Correct" in text:
            break
        if "Higher" in text:
            low = guess + 1
        else:
            assert "Lower" in text
            high = guess - 1
    else:
        pytest.fail("binary search did not finish")
    obs = guess_game.observe()
    assert obs.game_over and "code 0" in obs.result
    with pytest.raises(GameError) as exited:
        guess_game.act("1")
    assert exited.value.code == "game_over"


def test_keys_and_full_screen_mode(monkeypatch):
    script = (
        "import sys,tty,termios;fd=sys.stdin.fileno();tty.setraw(fd);"
        "sys.stdout.write('\\x1b[2J\\x1b[3;5Hpress a key');sys.stdout.flush();"
        "k=sys.stdin.read(1);sys.stdout.write('\\x1b[5;1Hgot '+repr(k));sys.stdout.flush();sys.stdin.read(1)"
    )
    monkeypatch.setenv(terminal.ENV_GAMES, json.dumps({"raw": {"command": f"{sys.executable} -c \"{script}\""}}))
    game = Terminal()
    try:
        game.start(program="raw")
        lines = game.observe().text.split("\n")
        assert lines[2] == "    press a key"
        game.act("keys:x")
        assert "got 'x'" in game.observe().text.split("\n")[4]
        with pytest.raises(GameError) as unknown:
            game.act("key:nope")
        assert unknown.value.code == "illegal_action" and "enter" in unknown.value.details["known_keys"]
    finally:
        game.close()
