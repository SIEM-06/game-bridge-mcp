# Writing an adapter

An adapter teaches the bridge one game. It is a subclass of `game_bridge.GameAdapter`; one instance is one running game session. The shortest real example is [`adapters/tictactoe.py`](../src/game_bridge/adapters/tictactoe.py).

## The contract

Class attributes:

| Attribute | Purpose |
| --- | --- |
| `name` | Short id the model uses in `start_game`, for example `"chess"` |
| `title` | Human readable name |
| `description` | One or two sentences for the model: what the game is and what actions look like |
| `options` | `{"option_name": "help text"}`. These become the keyword arguments of `start()`. Unknown options are rejected before your code runs |

Methods:

| Method | Must do |
| --- | --- |
| `start(**options)` | Begin a new game. Raise `GameError` for bad option values |
| `observe() -> Observation` | Return the current state. Must not change the game |
| `legal_actions() -> list[str] \| None` | Actions valid right now. Return `None` if input is free-form text, `[]` if the game is over |
| `act(action) -> str` | Apply one action and return a sentence describing what happened. Raise `GameError` if it is not allowed |
| `close()` | Optional. Release processes, sockets, files. Must be safe to call twice |
| `available()` | Optional classmethod returning `(ok, reason)`. Use it when the game needs something that may be missing (a library, a config value) |
| `action_help()` | Optional. Explains the input format when `legal_actions()` returns `None` |

`Observation` has `text` (what the model reads), `game_over`, `result`, and `data` (a small dict of structured extras shown as `key: value` lines).

## Guidelines

- **Write errors as advice.** `GameError` messages go straight to the model. "`'x9' is not a free cell. Free cells: 1, 2, 7.`" lets it recover; "invalid input" does not.
- **Keep the text view compact and stable.** The model reads it every turn. A fixed layout it can compare between turns beats a pretty one.
- **Resolve the opponent inside `act()`.** If the game has an automatic opponent, play its reply before returning, and mention it in the returned sentence.
- **Take secrets and commands from the environment, not from options.** Options are chosen by the model. Anything that decides what runs on the machine, or grants access, belongs to the person operating the server.
- **Make it reproducible.** Accept a `seed` option if the game has randomness; it makes tests and bug reports far easier.

## Registering

During development, point the server at your class:

```bash
GAME_BRIDGE_ADAPTERS="my_package.my_module:MyGame" game-bridge-mcp
```

To ship it as a package, declare an entry point in your `pyproject.toml`. Anyone who installs your package next to `game-bridge-mcp` gets the game automatically:

```toml
[project.entry-points."game_bridge.adapters"]
mygame = "my_package.my_module:MyGame"
```

To add it to this repository instead, put the module in `src/game_bridge/adapters/`, add one line to `BUILTIN` in `registry.py`, and add tests.

## Testing

Adapters are plain Python objects, so test them directly without MCP:

```python
def test_my_game():
    game = MyGame()
    game.start(seed=1)
    game.act(game.legal_actions()[0])
    assert not game.observe().game_over
```
